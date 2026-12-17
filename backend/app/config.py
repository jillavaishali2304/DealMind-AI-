"""Runtime configuration.

Hindsight is the memory system of record when HINDSIGHT_BASE_URL is set.
Without it, DealMind keeps a local bank (Postgres or SQLite plus a vector
index) so the product still learns across interactions.
"""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def _default_database_url() -> str:
    path = (BACKEND_ROOT / "dealmind.db").as_posix()
    return f"sqlite:///{path}"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "DealMind AI"
    database_url: str = Field(default_factory=_default_database_url)
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    hindsight_base_url: str = ""
    hindsight_api_key: str = ""
    hindsight_api_prefix: str = "/v1/default"

    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""

    qdrant_url: str = ""
    vector_size: int = 256

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def hindsight_enabled(self) -> bool:
        return bool(self.hindsight_base_url.strip())

    @property
    def qdrant_enabled(self) -> bool:
        return bool(self.qdrant_url.strip())

    @property
    def llm_enabled(self) -> bool:
        return bool(self.llm_api_key.strip())

    @property
    def resolved_llm_base_url(self) -> str:
        if self.llm_base_url.strip():
            return self.llm_base_url.rstrip("/")
        key = self.llm_api_key.strip()
        if key.startswith("gsk_"):
            return "https://api.groq.com/openai/v1"
        return "https://api.openai.com/v1"

    @property
    def resolved_llm_model(self) -> str:
        if self.llm_model.strip():
            return self.llm_model.strip()
        if self.llm_api_key.strip().startswith("gsk_"):
            return "llama-3.3-70b-versatile"
        return "gpt-4o-mini"


@lru_cache
def get_settings() -> Settings:
    return Settings()
