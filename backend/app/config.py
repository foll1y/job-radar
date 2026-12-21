from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = f"sqlite:///{(BACKEND_DIR / 'data' / 'job_radar.db').as_posix()}"
    auto_sync_minutes: int = 30
    http_timeout_sec: float = 15.0

    # Optional API keys for upgraded official API mode
    hirify_api_key: str = ""
    hirehi_api_key: str = ""
    hh_access_token: str = ""

    hh_user_agent: str = "SideGigRadar/1.0 (contact@sidegigradar.app)"
    browser_user_agent: str = (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
    )


settings = Settings()
