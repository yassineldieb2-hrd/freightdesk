"""Runtime configuration. All secrets come from environment variables / .env (never committed)."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    # Database
    database_url: str = "postgresql://postgres@127.0.0.1:54329/freightdesk"

    # API auth (header X-API-Key). Override in .env for anything non-local.
    api_key: str = "fd-local-dev-key"

    # AI provider: auto | anthropic | openai | ollama | rules
    ai_provider: str = "auto"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-haiku-5-5"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen3:4b-instruct-2507-q4_K_M"
    ai_timeout_seconds: float = 90.0
    # Load the Ollama model on API startup, and keep it in memory between requests.
    ollama_warmup: bool = True
    ollama_keep_alive: str = "30m"  # Ollama duration ("30m", "2h"); "-1" keeps it loaded indefinitely

    # Notifications: simulated unless explicitly switched to live
    notifications_mode: str = "simulated"  # simulated | live
    slack_webhook_url: str = ""

    # Fictional cost model (EUR) — see ARCHITECTURE.md
    dispatch_fee_eur: float = 120.0
    reschedule_admin_fee_eur: float = 35.0
    transshipment_fee_eur: float = 90.0
    transshipment_minutes: int = 45
    driver_cost_eur_per_hour: float = 32.0
    avg_speed_kmh: float = 68.0
    road_factor: float = 1.25  # straight-line → road distance

    # n8n (production webhook base, e.g. https://<your-instance>.app.n8n.cloud/webhook)
    n8n_webhook_base: str = ""

    # Planning
    max_recommendations: int = 5


@lru_cache
def get_settings() -> Settings:
    return Settings()
