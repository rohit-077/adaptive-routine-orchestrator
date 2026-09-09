from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Values that must never be accepted as a real JWT secret — the old committed
# default, plus a few common placeholders someone might copy-paste in.
_INSECURE_JWT_SECRETS = {
    "dev-only-change-me-please-change-me-please-change-me",
    "changeme",
    "secret",
    "",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "dev"
    app_base_url: str = "http://localhost:8000"
    web_base_url: str = "http://localhost:3000"
    log_level: str = "INFO"

    # Dev-only auth shortcut (X-User-Id header instead of a real JWT).
    # Requires BOTH app_env in {"dev","test"} AND this flag — double opt-in
    # so a misconfigured deploy can't leave it live by accident.
    dev_user_id: str = "00000000-0000-0000-0000-000000000001"
    allow_dev_auth_bypass: bool = False

    # Comma-separated list of allowed browser origins for CORS.
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    database_url: str
    database_pool_size: int = 5

    redis_url: str
    redis_key_prefix: str = "aro:"

    pinecone_api_key: str = ""
    pinecone_index: str = "aro"
    pinecone_env: str = "us-east-1-aws"
    pinecone_dim: int = 1536

    # Planner backend selector: "azure" | "github" | "openai".
    # "azure"  -> AzureChatOpenAI with the AZURE_OPENAI_* settings below.
    # "github" -> ChatOpenAI against GitHub Models (OpenAI-compatible).
    # "openai" -> ChatOpenAI against api.openai.com directly.
    planner_provider: str = "azure"

    # Azure OpenAI (canonical Planner backend per agent_prompts.md §1).
    azure_openai_api_key: str = ""
    azure_openai_endpoint: str = ""
    azure_openai_deployment: str = "gpt-4o"
    azure_openai_api_version: str = "2024-10-21"

    # Azure OpenAI mini deployment — used for chat/assistant where latency matters
    # more than reasoning depth.
    azure_openai_mini_api_key: str = ""
    azure_openai_mini_endpoint: str = ""
    azure_openai_mini_deployment: str = "gpt-4o-mini"
    azure_openai_mini_api_version: str = "2024-10-21"

    # OpenAI / OpenAI-compatible (GitHub Models, etc.) — used when
    # planner_provider != "azure".
    openai_api_key: str = ""
    openai_base_url: str = ""
    openai_planner_model: str = "gpt-4o"

    groq_api_key: str = ""
    google_api_key: str = ""

    embedding_provider: str = "openai"
    embedding_model: str = "text-embedding-3-small"

    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"

    vapid_public_key: str = ""
    vapid_private_key: str = ""
    vapid_subject: str = "mailto:you@example.com"

    nightly_replan_cron: str = "0 3 * * *"
    reflection_synthesis_cron: str = "0 4 * * *"

    feature_weekly_review: bool = True
    feature_debates_tab: bool = True

    # Auth (email + password → JWT). Required — no insecure default. Generate
    # with `openssl rand -hex 32`.
    jwt_secret: str
    jwt_alg: str = "HS256"
    jwt_ttl_hours: int = 24 * 7  # 7 days — shortened from 30; see jti revocation in _deps.py

    @field_validator("jwt_secret")
    @classmethod
    def _reject_insecure_jwt_secret(cls, v: str) -> str:
        if v in _INSECURE_JWT_SECRETS:
            raise ValueError(
                "JWT_SECRET is unset or set to a known placeholder value. "
                "Generate a real secret, e.g. `openssl rand -hex 32`."
            )
        if len(v) < 16:
            raise ValueError("JWT_SECRET must be at least 16 characters.")
        return v

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()
