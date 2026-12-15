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
    # WeKnora 外部知识源（AI 智能浏览器 / 外部 RAG）
    weknora_base_url: str = "http://weknora.test.internal"
    weknora_email: str = "weknora-test@example.com"
    weknora_password: str = ""
    weknora_api_key: str = ""
    # 禅道缺陷系统集成（row46/47/48：只展示概览，点击跳转禅道）
    # 地址与账号走 .env 的 ZENTAO_* 注入，代码里不写死
    zentao_base_url: str = ""
    zentao_account: str = ""
    zentao_password: str = ""
    zentao_product: str = ""
    # MySQL 直读通道（开源版 REST API 未开放时的兜底）
    zentao_db_host: str = ""
    zentao_db_port: str = "3306"
    zentao_db_name: str = "zentao"
    zentao_db_user: str = "root"
    zentao_db_password: str = ""
    zentao_ssh_host: str = ""
    zentao_ssh_user: str = ""
    zentao_ssh_password: str = ""
    zentao_ssh_container: str = "zentao-billnb666"
    # 质量中枢（main 分支引入）：本地模型 + Qdrant 向量库
    quality_model_url: str = "http://127.0.0.1:11434"
    quality_model_name: str = "qwen3:1.7b"
    quality_model_timeout_seconds: int = 180
    quality_vector_url: str = "http://127.0.0.1:6333"
    quality_embedding_model: str = "qwen3-embedding:0.6b"
    # InfluxDB 2.x（row36 实时性能报告持久化，环境变量优先）
    influxdb_url: str = "http://127.0.0.1:8086"
    influxdb_token: str = ""
    influxdb_org: str = "ai-studio"
    influxdb_bucket: str = "perf-metrics"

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
