from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "postgresql+psycopg://ai:ai_local_password@127.0.0.1:55432/ai_test_platform"
    app_env: str = "development"
    app_secret: str = "change-me-in-production"
    frontend_url: str = "http://localhost:8443"
    cookie_secure: bool = False
    cookie_name: str = "ast_refresh"
    cookie_path: str = "/api/v1/auth"
    access_token_minutes: int = 30
    refresh_token_days: int = 7
    seed_admin_password: str = ""
    upload_dir: str = "uploads"
    max_upload_mb: int = 50
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: str = ""
    llm_model: str = "gpt-4o-mini"
    codex_quota_viewer_id: str = ""
    codex_quota_account_id: str = ""
    codex_quota_cli: str = "codex"
    llm_timeout_seconds: int = 120
    oauth_providers_json: str = "{}"
    oauth_default_role: str = "只读"
    mcp_timeout_seconds: int = 20
    api_test_timeout_seconds: int = 15
    agent_service_url: str = "http://127.0.0.1:8088"
    agent_service_timeout_seconds: int = 60
    commerce_service_url: str = "http://127.0.0.1:8086/api"
    # Only an isolated test account may be configured; never copied into runtime snapshots.
    commerce_eval_project_id: str = ""
    commerce_eval_bearer_token: str = ""
    commerce_eval_customer_id: str = ""
    commerce_eval_order_id: str = ""
    allow_private_targets: bool = True
    appium_server_url: str = ""
    quality_model_url: str = "http://127.0.0.1:11434"
    quality_model_name: str = "qwen3:1.7b"
    quality_model_timeout_seconds: int = 180
    quality_vector_url: str = "http://127.0.0.1:6333"
    quality_embedding_model: str = "qwen3-embedding:0.6b"

    @property
    def oauth_providers(self) -> dict[str, dict[str, Any]]:
        try:
            value = json.loads(self.oauth_providers_json or "{}")
            return value if isinstance(value, dict) else {}
        except json.JSONDecodeError:
            return {}


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
