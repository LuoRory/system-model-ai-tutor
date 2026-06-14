from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parent.parent
KNOWLEDGE_DIR = ROOT_DIR / "knowledge"
STORAGE_DIR = ROOT_DIR / "storage"
DATA_DIR = ROOT_DIR / "data"
STATIC_DIR = ROOT_DIR / "static"
PAGES_DIR = STATIC_DIR / "pages"

load_dotenv(ROOT_DIR / ".env")
ENV_FILE = ROOT_DIR / ".env"


class Settings(BaseSettings):
    embedding_api_key: str = Field(default="", alias="EMBEDDING_API_KEY")
    embedding_base_url: str = Field(default="", alias="EMBEDDING_BASE_URL")
    embedding_model: str = Field(default="", alias="EMBEDDING_MODEL")
    chat_api_key: str = Field(default="", alias="CHAT_API_KEY")
    chat_base_url: str = Field(default="", alias="CHAT_BASE_URL")
    chat_model: str = Field(default="", alias="CHAT_MODEL")
    vision_api_key: str = Field(default="", alias="VISION_API_KEY")
    vision_base_url: str = Field(default="", alias="VISION_BASE_URL")
    vision_model: str = Field(default="", alias="VISION_MODEL")

    model_config = SettingsConfigDict(extra="ignore")

    @property
    def embedding_endpoint(self) -> "ModelEndpoint":
        return ModelEndpoint(
            base_url=self.embedding_base_url,
            api_key=self.embedding_api_key,
            model=self.embedding_model,
        )

    @property
    def chat_endpoint(self) -> "ModelEndpoint":
        return ModelEndpoint(
            base_url=self.chat_base_url,
            api_key=self.chat_api_key,
            model=self.chat_model,
        )

    @property
    def vision_endpoint(self) -> "ModelEndpoint":
        return ModelEndpoint(
            base_url=self.vision_base_url,
            api_key=self.vision_api_key,
            model=self.vision_model,
        )


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    validate_settings(settings)
    return settings


def get_settings_unchecked() -> Settings:
    return Settings()


def validate_settings(settings: Settings) -> None:
    endpoints = {
        "EMBEDDING": settings.embedding_endpoint,
        "CHAT": settings.chat_endpoint,
    }
    missing: list[str] = []
    for prefix, endpoint in endpoints.items():
        if not endpoint.base_url.strip():
            missing.append(f"{prefix}_BASE_URL")
        if not endpoint.api_key.strip():
            missing.append(f"{prefix}_API_KEY")
        if not endpoint.model.strip():
            missing.append(f"{prefix}_MODEL")
    if missing:
        names = ", ".join(missing)
        raise RuntimeError(f"正式上线配置缺失：{names}。请检查 .env。")


def missing_required_settings(settings: Settings, include_vision: bool = False) -> list[str]:
    endpoints = {
        "EMBEDDING": settings.embedding_endpoint,
        "CHAT": settings.chat_endpoint,
    }
    if include_vision:
        endpoints["VISION"] = settings.vision_endpoint
    missing: list[str] = []
    for prefix, endpoint in endpoints.items():
        if not endpoint.base_url.strip():
            missing.append(f"{prefix}_BASE_URL")
        if not endpoint.api_key.strip():
            missing.append(f"{prefix}_API_KEY")
        if not endpoint.model.strip():
            missing.append(f"{prefix}_MODEL")
    return missing


def clear_settings_cache() -> None:
    get_settings.cache_clear()
    load_dotenv(ENV_FILE, override=True)


class ModelEndpoint(BaseModel):
    base_url: str
    api_key: str
    model: str

    @property
    def normalized_base_url(self) -> str:
        return self.base_url.rstrip("/")

    @property
    def has_api_key(self) -> bool:
        return bool(self.api_key.strip())
