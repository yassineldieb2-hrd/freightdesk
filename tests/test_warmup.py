"""Ollama warm-up: runs in the background, never breaks startup, reports its state on /health."""
import pytest

from app.ai import extractor, warmup
from app.config import get_settings


@pytest.fixture(autouse=True)
def fresh_state(monkeypatch):
    monkeypatch.setattr(warmup, "_state", {"status": "not_started", "seconds": None, "error": None})
    yield
    get_settings.cache_clear()


def _run_and_wait():
    t = warmup.start()
    if t:
        t.join(timeout=5)
    return warmup.status()


def test_skipped_when_provider_is_not_ollama():
    # The test suite runs with AI_PROVIDER=rules.
    assert _run_and_wait()["status"] == "skipped"


def test_disabled_by_setting(monkeypatch):
    monkeypatch.setenv("OLLAMA_WARMUP", "false")
    get_settings.cache_clear()
    assert warmup.start() is None
    assert warmup.status()["status"] == "disabled"


def test_ready_after_one_ollama_call(monkeypatch):
    calls = []
    monkeypatch.setattr(extractor, "active_provider", lambda: "ollama")
    monkeypatch.setattr(extractor, "_ollama", lambda text: calls.append(text) or "{}")
    st = _run_and_wait()
    assert st["status"] == "ready" and st["seconds"] is not None
    assert calls == [warmup.WARMUP_MESSAGE]


def test_failure_is_reported_not_raised(monkeypatch):
    def boom(text):
        raise ConnectionError("ollama down")

    monkeypatch.setattr(extractor, "active_provider", lambda: "ollama")
    monkeypatch.setattr(extractor, "_ollama", boom)
    st = _run_and_wait()
    assert st["status"] == "failed" and st["error"] == "ConnectionError"


def test_keep_alive_sent_with_every_ollama_call(monkeypatch):
    sent = {}

    class Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"message": {"content": "{}"}}

    monkeypatch.setattr(extractor.httpx, "post", lambda url, json, timeout: sent.update(json) or Resp())
    extractor._ollama("hello")
    assert sent["keep_alive"] == get_settings().ollama_keep_alive


def test_health_reports_warmup(client):
    data = client.get("/health").json()["data"]
    assert data["ai_warmup"]["status"] in {"skipped", "not_started", "disabled"}
