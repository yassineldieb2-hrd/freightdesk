"""Load the local Ollama model ahead of the first real request.

A cold Ollama model has to be read from disk into memory before it can answer, which made the
first driver message after an API restart take 25-70 s. On startup we send one extraction shaped
exactly like a real one (same system prompt and JSON schema), in a background thread so the API
starts serving at once. Every Ollama call also passes `keep_alive`, so the model is not unloaded
after Ollama's default 5 idle minutes.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any

from ..config import get_settings

log = logging.getLogger("freightdesk.ai.warmup")

_lock = threading.Lock()
_state: dict[str, Any] = {"status": "not_started", "seconds": None, "error": None}

WARMUP_MESSAGE = "Warm-up check: my truck is delayed about 30 minutes near Poznań."


def status() -> dict[str, Any]:
    with _lock:
        return dict(_state)


def _set(**kw: Any) -> None:
    with _lock:
        _state.update(kw)


def _run() -> None:
    # Imported here so this module stays cheap to import and easy to test.
    from .extractor import _ollama, active_provider

    if active_provider() != "ollama":
        _set(status="skipped", error="active AI provider is not Ollama")
        return
    _set(status="warming")
    started = time.perf_counter()
    try:
        _ollama(WARMUP_MESSAGE)
    except Exception as e:  # noqa: BLE001 — warm-up must never take the API down
        _set(status="failed", seconds=round(time.perf_counter() - started, 1), error=type(e).__name__)
        log.warning("Ollama warm-up failed: %s", type(e).__name__)
        return
    secs = round(time.perf_counter() - started, 1)
    _set(status="ready", seconds=secs, error=None)
    log.info("Ollama model %s warmed up in %.1fs", get_settings().ollama_model, secs)


def start() -> threading.Thread | None:
    """Start the warm-up in the background. Returns the thread, or None when disabled."""
    if not get_settings().ollama_warmup:
        _set(status="disabled")
        return None
    t = threading.Thread(target=_run, name="ollama-warmup", daemon=True)
    t.start()
    return t
