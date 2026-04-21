"""Centralised configuration loaded from environment variables."""

from __future__ import annotations

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings — all values come from env vars or .env file."""

    # --- GitHub ---
    github_app_id: str = ""
    github_private_key: str = ""
    github_webhook_secret: str = ""
    github_token: str = ""  # PAT fallback for local dev

    # --- LLM provider ---
    llm_provider: str = "ollama"  # "anthropic", "ollama", "openai_compatible"
    llm_model: str = "llama3.2"  # model name for any provider
    llm_max_tokens: int = 4096
    llm_context_window: int = 128000  # model context window in tokens (llama3.2=128K)
    llm_chunk_size: int = 3  # max files per LLM chunk (0 = no chunking)

    # --- Anthropic ---
    anthropic_api_key: str = ""

    # --- Ollama (local models) ---
    ollama_base_url: str = "http://localhost:11434"

    # --- OpenAI-compatible (vLLM, LM Studio, etc.) ---
    openai_compat_base_url: str = "http://localhost:8080/v1"
    openai_compat_api_key: str = "not-needed"

    # --- Redis ---
    redis_url: str = "redis://localhost:6379/0"

    # --- PostgreSQL ---
    database_url: str = "postgresql+asyncpg://reviewer:reviewer@localhost:5432/code_reviewer"

    # --- Docker sandbox ---
    sandbox_image: str = "code-reviewer-sandbox:latest"
    sandbox_timeout_seconds: int = 120
    sandbox_memory_limit: str = "512m"
    sandbox_cpu_limit: float = 1.0
    sandbox_network_disabled: bool = True

    # --- Server ---
    host: str = "0.0.0.0"
    port: int = 8000
    log_level: str = "info"

    # --- Review thresholds ---
    severity_fail_threshold: str = "high"  # "critical", "high", "medium", "low"
    max_comments_per_review: int = 25

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8", "extra": "ignore"}


settings = Settings()
