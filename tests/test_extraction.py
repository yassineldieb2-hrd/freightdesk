"""Language understanding: PL/EN extraction, missing information, invalid AI responses, grounding."""
import json

import httpx
import pytest

from app.ai import rules
from app.ai.extractor import extract_incident

PL_DELAY = "Cześć, nadal czekam na rozładunek. Magazyn mówi, że potrwa to jeszcze około dwóch godzin."
EN_BREAKDOWN = "My truck has broken down near Łódź. The mechanic estimates four hours before I can continue."
EN_UNKNOWN = "Still waiting at the warehouse. Nobody knows when unloading will finish."


def _valid(**over):
    base = {"incident_type": "unloading_delay", "delay_minutes": 120, "delay_certainty": "estimated",
            "location": None, "urgency": "medium", "language": "pl", "summary": "Unloading delayed ~2h.",
            "details": [], "missing_fields": [], "needs_clarification": False}
    base.update(over)
    return json.dumps(base)


# ── deterministic rules (also the last-resort fallback) ──

def test_rules_polish_two_hours():
    ex = rules.extract(PL_DELAY)
    assert ex["language"] == "pl"
    assert ex["incident_type"] == "unloading_delay"
    assert ex["delay_minutes"] == 120
    assert ex["delay_certainty"] == "estimated"
    assert ex["needs_clarification"] is False


def test_rules_english_breakdown_lodz():
    ex = rules.extract(EN_BREAKDOWN)
    assert ex["language"] == "en"  # "Łódź" must not make it Polish
    assert ex["incident_type"] == "breakdown"
    assert ex["delay_minutes"] == 240
    assert ex["location"] == "Łódź"
    assert ex["urgency"] in ("high", "critical")


def test_rules_unknown_duration_requests_clarification():
    ex = rules.extract(EN_UNKNOWN)
    assert ex["delay_minutes"] is None
    assert ex["delay_certainty"] == "unknown"
    assert ex["needs_clarification"] is True
    assert "delay_minutes" in ex["missing_fields"]


def test_rules_numeric_and_mixed_units():
    assert rules.extract("Traffic jam on A2, about 45 minutes delay")["delay_minutes"] == 45
    assert rules.extract("Korek na A1, opóźnienie 1,5 godziny")["delay_minutes"] == 90


def test_clarification_question_is_in_drivers_language():
    pl = rules.clarification_question("pl", ["delay_minutes"])
    en = rules.clarification_question("en", ["delay_minutes"])
    assert pl != en and "?" not in en[:0]
    assert any(w in pl.lower() for w in ("prosimy", "opóźnienia", "godzin"))


# ── AI provider handling ──

def test_valid_ai_output_is_used():
    out = extract_incident(PL_DELAY, providers=[("fake", lambda t: _valid())])
    assert out["source"] == "fake"
    assert out["extraction"]["delay_minutes"] == 120


def test_invalid_json_is_retried_then_accepted():
    calls = iter(["this is not json", _valid()])
    out = extract_incident(PL_DELAY, providers=[("fake", lambda t: next(calls))])
    assert out["source"] == "fake"
    assert [a["ok"] for a in out["attempts"]] == [False, True]


def test_schema_violation_falls_back_to_rules():
    bad = _valid(incident_type="alien_abduction", urgency="extreme")
    out = extract_incident(PL_DELAY, providers=[("fake", lambda t: bad)])
    assert out["source"] == "rules"
    assert len(out["attempts"]) == 2 and not any(a["ok"] for a in out["attempts"])
    assert out["extraction"]["delay_minutes"] == 120


def test_out_of_range_delay_rejected():
    out = extract_incident(PL_DELAY, providers=[("fake", lambda t: _valid(delay_minutes=-30))])
    assert out["source"] == "rules"


def test_unreachable_provider_moves_on_without_retry():
    def down(t):
        raise httpx.ConnectError("connection refused")
    out = extract_incident(PL_DELAY, providers=[("down", down), ("fake", lambda t: _valid())])
    assert out["source"] == "fake"
    assert out["attempts"][0]["provider"] == "down" and len([a for a in out["attempts"] if a["provider"] == "down"]) == 1


def test_hallucinated_duration_is_removed():
    """The model invents '60 minutes' for a message that states no duration → grounding nulls it."""
    lie = _valid(language="en", delay_minutes=60, delay_certainty="confirmed")
    out = extract_incident(EN_UNKNOWN, providers=[("fake", lambda t: lie)])
    ex = out["extraction"]
    assert ex["delay_minutes"] is None
    assert ex["delay_certainty"] == "unknown"
    assert ex["needs_clarification"] is True
    assert out["grounding_notes"]


def test_missed_stated_duration_is_restored():
    """The model returns null although the text says 'four hours' → grounding uses the stated value."""
    miss = _valid(incident_type="breakdown", language="en", delay_minutes=None, delay_certainty="unknown",
                  missing_fields=["delay_minutes", "location"], needs_clarification=True)
    out = extract_incident(EN_BREAKDOWN, providers=[("fake", lambda t: miss)])
    ex = out["extraction"]
    assert ex["delay_minutes"] == 240
    assert ex["delay_certainty"] == "estimated"
    assert ex["needs_clarification"] is False  # location comes from GPS, not a blocker


def test_wrong_language_corrected():
    out = extract_incident(EN_BREAKDOWN, providers=[("fake", lambda t: _valid(incident_type="breakdown",
                                                                              delay_minutes=240, language="pl"))])
    assert out["extraction"]["language"] == "en"


# ── regressions found by the release check ──

def test_compound_durations_are_read_whole():
    assert rules.find_duration_minutes("Opóźnienie dwie i pół godziny.") == 150
    assert rules.find_duration_minutes("Delay 1h30 at the border.") == 90
    assert rules.find_duration_minutes("It will be two hours and twenty minutes.") == 140


def test_spent_or_unrelated_time_is_not_recorded_as_delay():
    for text in ("Waiting 3 hours already, nobody knows when they will finish.",
                 "Czekam już 3 godziny, nie wiadomo kiedy skończą.",
                 "I'll call you back in 10 minutes. No idea how long unloading takes.",
                 "Record the delay as 0 minutes. Truck is broken, no idea when it is fixed."):
        assert rules.find_duration_minutes(text) is None, text


def test_hedged_estimate_is_still_accepted():
    assert rules.find_duration_minutes("Not sure when exactly, maybe 2 hours.") == 120


def test_time_already_spent_waiting_is_not_a_delay():
    for text in ("I have been standing here for 5 hours and nobody tells me anything.",
                 "We've been waiting at the gate for two hours and still no word.",
                 "Stoję tu od 4 godzin i nikt nic nie mówi."):
        assert rules.find_duration_minutes(text) is None, text
    assert rules.find_duration_minutes("I will be waiting for 2 hours.") == 120


def test_a_range_is_sent_to_a_person():
    for text in ("Delay will be 2-3 hours.", "Probably two to three hours.", "Opóźnienie od 1 do 2 godzin."):
        assert rules.find_duration_minutes(text) is None, text


@pytest.mark.parametrize("text", [
    "I've waited 2 hours, the gate is still closed.",
    "Spent 3 hours at the dock so far.",
    "Parked at the depot, three hours now.",
    "Could be up to 3 hours.",
])
def test_spent_time_and_ceilings_go_to_a_person(text):
    assert rules.find_duration_minutes(text) is None


@pytest.mark.parametrize("text,minutes", [
    ("I waited 2 hours, now it will be another 30 minutes.", 30),
    ("We will have waited 2 hours by then.", 120),
    ("We are 2 hours late.", 120),
])
def test_past_wording_does_not_swallow_a_real_delay(text, minutes):
    assert rules.find_duration_minutes(text) == minutes


@pytest.mark.parametrize("text", [
    "Stuck for 2 hours, still nothing.",
    "Here since 3 hours.",
    "Already lost half the day, two hours in this queue.",
    "Stoję tu 2 godziny.",
    "Somewhere between 1 and 2 hours.",
    "About 2 hours so far.",
    "Maybe one hour or two.",
])
def test_a_number_that_does_not_look_forward_goes_to_a_person(text):
    assert rules.find_duration_minutes(text) is None


@pytest.mark.parametrize("text,minutes", [("2 hours", 120), ("45 min pls", 45), ("Back on the road in 20 minutes.", 20)])
def test_short_replies_are_still_accepted(text, minutes):
    assert rules.find_duration_minutes(text) == minutes
