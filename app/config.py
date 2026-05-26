"""Application settings loaded from environment.

All configuration goes through this module. Never read os.environ directly
elsewhere in the codebase.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # API keys
    anthropic_api_key: str
    voyage_api_key: str
    resume_factory_key: str

    # Paths
    corpus_dir: Path = Field(default=Path("./corpus"))
    output_dir: Path = Field(default=Path("./outputs"))
    lancedb_dir: Path = Field(default=Path("./.lancedb"))

    # Models
    anthropic_model_generation: str = "claude-sonnet-4-6"
    anthropic_model_classification: str = "claude-haiku-4-5-20251001"
    voyage_embed_model: str = "voyage-3"

    # Pipeline tuning
    ats_pass_threshold: int = 85
    max_refinement_passes: int = 1
    retrieval_top_k_experience: int = 12
    retrieval_top_k_scaffold: int = 1
    retrieval_top_k_cover_voice: int = 2

    # Git write-back (optional)
    corpus_repo_url: str = ""
    corpus_repo_token: str = ""
    corpus_repo_branch: str = "main"

    # Queue + batching (ADR-008)
    queue_db_path: Path = Field(default=Path("./.data/queue.db"))
    batch_flush_size: int = 8
    batch_flush_wait_s: int = 1200  # 20 min
    batch_poll_interval_s: int = 120
    worker_tick_interval_s: int = 30
    batch_completion_window_h: int = 24

    # Notifications (Phase 17)
    notify_email: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""  # defaults to smtp_user if blank
    smtp_use_tls: bool = True

    # Public base URL used for workspace links in notifications.
    public_base_url: str = "http://localhost:8000"

    # Logging
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
