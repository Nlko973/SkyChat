from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    host: str = "0.0.0.0"
    port: int = 8765
    lan_ip: str | None = None
    access_token: str = "change-this-token"
    window_title: str = "Sky"
    input_backend: str = "pydirectinput"
    ocr_interval_seconds: float = 1.0
    ocr_language: str = "eng+rus"
    ocr_region_height: int = 800
    ocr_region_width_ratio: float = 0.35
    ocr_region_top_ratio: float = 0.0
    ocr_region_height_ratio: float = 1.0
    ocr_min_confidence: float = 55.0
    log_level: str = "INFO"
    log_file: str = "logs/skychat.log"

    model_config = SettingsConfigDict(env_prefix="SKYCHAT_", env_file=".env", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()
