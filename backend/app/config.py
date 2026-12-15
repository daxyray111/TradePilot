from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str
    secret_key: str = Field(min_length=32)
    encryption_key: str
    cookie_secure: bool = True
    cors_origins: list[str] = []
    access_minutes: int = 15
    refresh_days: int = 7
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    mail_from: str = "no-reply@example.com"
    live_trading: bool = False  # real money; keep off until licensed and reviewed
    live_max_order: int = 50
    llm_api_key: str = ""
    llm_model: str = "claude-sonnet-5-5"
    resend_api_key: str = ""  # email over HTTPS (Railway blocks SMTP on most plans); takes priority over SMTP_HOST
    owner_email: str = ""  # this address becomes Super Administrator when its email is verified

    @field_validator("database_url")
    @classmethod
    def driver(cls, v: str) -> str:
        """Railway and Heroku hand out postgres:// or postgresql://; SQLAlchemy needs the psycopg 3 driver named."""
        for old in ("postgres://", "postgresql://"):
            if v.startswith(old):
                return "postgresql+psycopg://" + v[len(old):]
        return v


settings = Settings()
