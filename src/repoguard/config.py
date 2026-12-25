"""12-Factor validated configuration for repoguard."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ProviderName = Literal["vertex_ai", "gemini_api", "nvidia", "offline_stub"]


class Settings(BaseSettings):
    """Validated runtime settings loaded from environment / .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # 1. Primary: Vertex AI (GCP Credits)
    google_genai_use_vertexai: bool = Field(default=False, alias="GOOGLE_GENAI_USE_VERTEXAI")
    google_cloud_project: str | None = Field(default=None, alias="GOOGLE_CLOUD_PROJECT")
    google_cloud_location: str = Field(default="us-central1", alias="GOOGLE_CLOUD_LOCATION")

    # 2. Fallback 1: Gemini API Key
    gemini_api_key: str | None = Field(default=None, alias="GEMINI_API_KEY")

    # 3. Fallback 2: NVIDIA Build API (Nemotron models)
    nvidia_api_key: str | None = Field(default=None, alias="NVIDIA_API_KEY")
    nvidia_base_url: str = Field(
        default="https://integrate.api.nvidia.com/v1",
        alias="NVIDIA_BASE_URL",
    )
    nvidia_model_fast: str = Field(
        default="nvidia_nim/nvidia/nemotron-3.5-lightning-30b-a3b",
        alias="NVIDIA_MODEL_FAST",
    )
    nvidia_model_strong: str = Field(
        default="nvidia_nim/nvidia/nemotron-3.5-super-vl-120b-a12b",
        alias="NVIDIA_MODEL_STRONG",
    )

    # Model routing & reliability guardrails
    model_fast: str = Field(default="gemini-3.5-flash-lite", alias="MODEL_FAST")
    model_strong: str = Field(default="gemini-3.5-flash", alias="MODEL_STRONG")
    llm_timeout_seconds: float = Field(default=45.0, ge=5.0, le=300.0, alias="LLM_TIMEOUT_SECONDS")
    llm_max_retries: int = Field(default=3, ge=0, le=6, alias="LLM_MAX_RETRIES")
    max_mcp_tool_calls: int = Field(default=10, ge=1, le=50, alias="MAX_MCP_TOOL_CALLS")
    max_tokens_per_review: int = Field(default=150000, ge=1000, alias="MAX_TOKENS_PER_REVIEW")
    max_cost_usd_per_review: float = Field(default=0.25, gt=0.0, alias="MAX_COST_USD_PER_REVIEW")

    # Storage & adapters
    repoguard_db_path: Path = Field(
        default=Path(".repoguard/repoguard.db"),
        alias="REPOGUARD_DB_PATH",
    )
    default_repo_path: Path = Field(default=Path("./demo_repo"), alias="DEFAULT_REPO_PATH")
    github_token: str | None = Field(default=None, alias="GITHUB_TOKEN")

    # Optional Langfuse LLM Observability
    langfuse_public_key: str | None = Field(default=None, alias="LANGFUSE_PUBLIC_KEY")
    langfuse_secret_key: str | None = Field(default=None, alias="LANGFUSE_SECRET_KEY")
    langfuse_host: str = Field(
        default="https://cloud.langfuse.com",
        alias="LANGFUSE_HOST",
    )

    @model_validator(mode="after")
    def _validate_vertex_config(self) -> Settings:
        if self.google_genai_use_vertexai and not self.google_cloud_project:
            raise ValueError(
                "GOOGLE_CLOUD_PROJECT must be set when GOOGLE_GENAI_USE_VERTEXAI=TRUE"
            )
        return self

    def resolve_provider(self) -> ProviderName:
        """Select active LLM provider: Vertex AI -> NVIDIA Build -> Gemini API -> offline stub."""
        if self.google_genai_use_vertexai and self.google_cloud_project:
            return "vertex_ai"
        if self.nvidia_api_key:
            return "nvidia"
        if self.gemini_api_key:
            return "gemini_api"
        return "offline_stub"

    def resolve_models(self, provider: ProviderName | None = None) -> tuple[str, str]:
        """Return (fast_model, strong_model) for the active or specified provider."""
        target = provider or self.resolve_provider()
        if target == "nvidia":
            return self.nvidia_model_fast, self.nvidia_model_strong
        return self.model_fast, self.model_strong
