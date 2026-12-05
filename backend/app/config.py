"""Application configuration.

Everything is configured through environment variables (or a local `.env` file
next to `requirements.txt`). Secrets such as API keys are held as `SecretStr`
so they never show up in logs, reprs or API responses.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent

OPENAI_DEFAULT_BASE_URL = "https://api.openai.com/v1"
OLLAMA_DEFAULT_BASE_URL = "http://localhost:11434"

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md", ".markdown"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_prefix="NOVA_",
        extra="ignore",
        case_sensitive=False,
    )

    # --- storage -----------------------------------------------------------
    data_dir: Path = BACKEND_DIR / "data"

    # --- LLM ---------------------------------------------------------------
    # openai     -> any OpenAI-compatible /chat/completions API (OpenAI, Groq, OpenRouter, LM Studio ...)
    # ollama     -> a local Ollama server
    # extractive -> no LLM at all: returns the most relevant passages (local test mode)
    llm_provider: str = "openai"
    llm_model: str = "gpt-4o-mini"
    llm_base_url: str = ""  # empty = provider default
    llm_api_key: SecretStr = Field(
        default=SecretStr(""),
        validation_alias=AliasChoices("NOVA_LLM_API_KEY", "OPENAI_API_KEY"),
    )
    llm_temperature: float = 0.2
    llm_timeout_seconds: float = 120.0

    # --- embeddings --------------------------------------------------------
    # sentence-transformers -> local model (downloaded once from Hugging Face)
    # hashing               -> tiny offline embedder, used for automated tests
    embedding_provider: str = "sentence-transformers"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"

    # --- ingestion defaults (approximate tokens; 1 token ~ 4 characters) -----
    chunk_size: int = 256
    chunk_overlap: int = 48
    max_upload_mb: int = 25

    # --- retrieval defaults --------------------------------------------------
    top_k: int = 5
    similarity_threshold: float = 0.25
    history_messages: int = 6

    # --- server ------------------------------------------------------------
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def chroma_dir(self) -> Path:
        return self.data_dir / "chroma"

    @property
    def sqlite_path(self) -> Path:
        return self.data_dir / "nova.sqlite3"

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def effective_llm_base_url(self) -> str:
        if self.llm_base_url:
            return self.llm_base_url.rstrip("/")
        if self.llm_provider == "ollama":
            return OLLAMA_DEFAULT_BASE_URL
        return OPENAI_DEFAULT_BASE_URL

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.uploads_dir.mkdir(parents=True, exist_ok=True)
        self.chroma_dir.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.ensure_dirs()
    return s
