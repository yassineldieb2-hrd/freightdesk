"""Incident extraction: LLM for language understanding, strict validation, deterministic grounding.

Pipeline
  1. Ask the configured LLM for JSON (Anthropic → OpenAI → local Ollama, or forced via AI_PROVIDER).
  2. Validate with Pydantic. Invalid / non-JSON output → one retry → fall back to the rules extractor.
  3. Ground the result against the text: a delay duration is accepted only if the driver actually
     stated one; if the driver says nobody knows, the duration is forced to null. The LLM can never
     invent operational facts.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Callable, Literal

import httpx
from pydantic import BaseModel, Field, ValidationError, field_validator

from ..config import get_settings
from ..engine.geo import resolve_city
from . import rules

log = logging.getLogger("freightdesk.ai")

IncidentType = Literal["unloading_delay", "loading_delay", "breakdown", "traffic", "accident", "border_delay", "other"]


class Extraction(BaseModel):
    incident_type: IncidentType
    delay_minutes: int | None = Field(default=None, ge=0, le=4320)
    delay_certainty: Literal["confirmed", "estimated", "unknown"]
    location: str | None = Field(default=None, max_length=120)
    urgency: Literal["low", "medium", "high", "critical"]
    language: Literal["pl", "en", "de", "other"]
    summary: str = Field(max_length=400)
    details: list[str] = Field(default_factory=list, max_length=10)
    missing_fields: list[str] = Field(default_factory=list)
    needs_clarification: bool

    @field_validator("location")
    @classmethod
    def _blank_to_none(cls, v):
        return v or None


SYSTEM_PROMPT = """You extract structured incident data from truck drivers' messages for a logistics dispatcher.
Messages may be in Polish, English or German. Reply with ONE JSON object and nothing else:
{
 "incident_type": "unloading_delay|loading_delay|breakdown|traffic|accident|border_delay|other",
 "delay_minutes": integer or null,
 "delay_certainty": "confirmed|estimated|unknown",
 "location": string or null,
 "urgency": "low|medium|high|critical",
 "language": "pl|en|de|other",
 "summary": "one short English sentence",
 "details": ["short English facts stated in the message"],
 "missing_fields": ["delay_minutes" if no duration is stated, ...],
 "needs_clarification": true|false
}
Rules:
- NEVER guess. If the message does not state a duration, delay_minutes MUST be null, delay_certainty "unknown",
  and needs_clarification true.
- Convert stated durations to minutes ("około dwóch godzin" = 120, "four hours" = 240).
- A duration given by the driver, warehouse or mechanic is "estimated" unless explicitly confirmed.
- location: only a place named in the message (city/road), else null.
- urgency: accident or injury = critical; breakdown or >= 3h delay = high; otherwise medium or low."""


class ExtractionError(Exception):
    pass


def _parse_json(raw: str) -> dict:
    raw = raw.strip()
    raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.MULTILINE).strip()
    raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
    start, end = raw.find("{"), raw.rfind("}")
    if start == -1 or end == -1:
        raise ExtractionError("model did not return a JSON object")
    return json.loads(raw[start:end + 1])


# ───────────── providers (each returns raw text) ─────────────

def _anthropic(text: str) -> str:
    s = get_settings()
    r = httpx.post(
        "https://api.anthropic.com/v1/messages",
        headers={"x-api-key": s.anthropic_api_key, "anthropic-version": "2023-06-01",
                 "content-type": "application/json"},
        json={"model": s.anthropic_model, "max_tokens": 600, "temperature": 0, "system": SYSTEM_PROMPT,
              "messages": [{"role": "user", "content": f"Driver message:\n{text}"}]},
        timeout=s.ai_timeout_seconds,
    )
    r.raise_for_status()
    return "".join(b.get("text", "") for b in r.json()["content"])


def _openai(text: str) -> str:
    s = get_settings()
    r = httpx.post(
        "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {s.openai_api_key}"},
        json={"model": s.openai_model, "temperature": 0, "response_format": {"type": "json_object"},
              "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                           {"role": "user", "content": f"Driver message:\n{text}"}]},
        timeout=s.ai_timeout_seconds,
    )
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


def _ollama(text: str) -> str:
    s = get_settings()
    r = httpx.post(
        f"{s.ollama_url}/api/chat",
        json={"model": s.ollama_model, "stream": False, "format": Extraction.model_json_schema(),
              "keep_alive": s.ollama_keep_alive, "options": {"temperature": 0},
              "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                           {"role": "user", "content": f"Driver message:\n{text}"}]},
        timeout=s.ai_timeout_seconds,
    )
    r.raise_for_status()
    return r.json()["message"]["content"]


def ollama_available() -> bool:
    s = get_settings()
    try:
        r = httpx.get(f"{s.ollama_url}/api/tags", timeout=2)
        return r.status_code == 200 and any(m["name"] == s.ollama_model for m in r.json().get("models", []))
    except Exception:
        return False


def provider_chain() -> list[tuple[str, Callable[[str], str]]]:
    s = get_settings()
    p = s.ai_provider.lower()
    if p == "rules":
        return []
    if p == "anthropic":
        return [("anthropic", _anthropic)]
    if p == "openai":
        return [("openai", _openai)]
    if p == "ollama":
        return [("ollama", _ollama)]
    chain = []
    if s.anthropic_api_key:
        chain.append(("anthropic", _anthropic))
    if s.openai_api_key:
        chain.append(("openai", _openai))
    if ollama_available():
        chain.append(("ollama", _ollama))
    return chain


def active_provider() -> str:
    chain = provider_chain()
    return chain[0][0] if chain else "rules"


# ───────────── grounding ─────────────

def ground(ex: Extraction, text: str) -> tuple[Extraction, list[str]]:
    """Force LLM output to agree with what the message actually says. Returns (extraction, notes)."""
    notes: list[str] = []
    stated = rules.find_duration_minutes(text)
    unknown = rules.states_unknown(text)
    data = ex.model_dump()
    if stated is None and data["delay_minutes"] is not None:
        notes.append(f"model proposed delay_minutes={data['delay_minutes']} but the message states no duration; discarded")
        data["delay_minutes"] = None
    if stated is not None and data["delay_minutes"] != stated:
        notes.append(f"model delay_minutes={data['delay_minutes']} replaced by stated duration {stated}")
        data["delay_minutes"] = stated
    if unknown and stated is None:
        data["delay_minutes"] = None
    if data["delay_minutes"] is None:
        data["delay_certainty"] = "unknown"
        if "delay_minutes" not in data["missing_fields"]:
            data["missing_fields"].append("delay_minutes")
    else:
        if data["delay_certainty"] == "unknown":
            data["delay_certainty"] = "estimated"
        data["missing_fields"] = [f for f in data["missing_fields"] if f != "delay_minutes"]
    if data["location"]:
        city = resolve_city(data["location"]) or rules.detect_location(data["location"])
        if city and (rules.detect_location(text) == city or city.lower() in text.lower()):
            data["location"] = city
        elif data["location"].lower() not in text.lower():
            notes.append(f"model location '{data['location']}' not found in message; discarded")
            data["location"] = rules.detect_location(text)
    else:
        data["location"] = rules.detect_location(text)
    lang = rules.detect_language(text)
    if data["language"] != lang:
        notes.append(f"model language '{data['language']}' replaced by detected '{lang}'")
        data["language"] = lang
    # Only facts the engine cannot get elsewhere block the workflow (location comes from vehicle GPS).
    blocking = {"delay_minutes", "incident_type"}
    data["missing_fields"] = [f for f in data["missing_fields"] if f in blocking]
    if data["incident_type"] != "other":
        data["missing_fields"] = [f for f in data["missing_fields"] if f != "incident_type"]
    data["needs_clarification"] = bool(data["missing_fields"]) or data["delay_minutes"] is None
    return Extraction.model_validate(data), notes


# ───────────── public entry point ─────────────

def extract_incident(text: str, providers: list[tuple[str, Callable[[str], str]]] | None = None) -> dict:
    """Returns {"extraction": {...}, "source": provider, "attempts": [...], "grounding_notes": [...]}."""
    chain = provider_chain() if providers is None else providers
    attempts: list[dict] = []
    for name, call in chain:
        for attempt in (1, 2):
            try:
                raw = call(text)
                ex = Extraction.model_validate(_parse_json(raw))
                ex, notes = ground(ex, text)
                attempts.append({"provider": name, "attempt": attempt, "ok": True})
                return {"extraction": ex.model_dump(), "source": name, "attempts": attempts, "grounding_notes": notes}
            except (ValidationError, ExtractionError, json.JSONDecodeError, KeyError, TypeError) as e:
                attempts.append({"provider": name, "attempt": attempt, "ok": False,
                                 "error": f"invalid output: {str(e)[:200]}"})
            except httpx.HTTPError as e:
                attempts.append({"provider": name, "attempt": attempt, "ok": False,
                                 "error": f"provider unreachable: {str(e)[:200]}"})
                break  # network problems: go to next provider rather than retrying
    ex = Extraction.model_validate(rules.extract(text))
    ex, notes = ground(ex, text)
    return {"extraction": ex.model_dump(), "source": "rules", "attempts": attempts, "grounding_notes": notes}
