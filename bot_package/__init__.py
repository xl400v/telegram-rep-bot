from typing import Optional, List 
from pydantic import field_validator
from pydantic_settings import SettingsConfigDict, BaseSettings


class Settings(BaseSettings):
    admin_ids: List[int] = []
    bot_token: str
    database_url: str = "data/sqlite3.db"
    log_level: str = "INFO"
    stamp_name: str = "DROPS"
    
    # Необязательные параметры (дефолтные публичные ключи Telegram)
    api_id: int = 2040
    api_hash: str = "b18441a1ff607e10a989891a5462e627"
    
    # Прокси-настройки (опционально)
    proxy_servers: List[str] = []
    proxy_secret: Optional[str] = None

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        enable_decoding=False,
        case_sensitive=False,
        extra="ignore"
    )

    @field_validator("api_id", mode="before")
    @classmethod
    def parse_empty_api_id(cls, v):
        if v == "" or v is None:
            return 2040
        return int(v)

    @field_validator("api_hash", mode="before")
    @classmethod
    def parse_empty_api_hash(cls, v):
        if not v:
            return "b18441a1ff607e10a989891a5462e627"
        return v

    @field_validator("admin_ids", mode="before")
    @classmethod
    def parse_admin_ids(cls, v):
        if isinstance(v, str):
            return [int(x.strip()) for x in v.split(",") if x.strip()]
        if isinstance(v, int):
            return [v]
        return v or []

    @field_validator("proxy_servers", mode="before")
    @classmethod
    def parse_proxy_servers(cls, v):
        if isinstance(v, str):
            return [x.strip() for x in v.split(",") if x.strip()]
        return v or []


config = Settings()