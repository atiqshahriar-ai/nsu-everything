from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID
from zoneinfo import ZoneInfo

from cryptography.fernet import Fernet
from psycopg import ProgrammingError
from psycopg.conninfo import conninfo_to_dict
from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", env_prefix="NSU_", hide_input_in_errors=True
    )

    environment: Literal["development", "test", "production"] = "development"
    database_url: SecretStr | None = None
    worker_database_url: SecretStr | None = None
    supabase_url: str | None = None
    supabase_jwt_secret: SecretStr | None = None
    demo_auth: bool = False
    cors_origins: list[str] = ["http://localhost:5173"]
    credential_keys: list[SecretStr] = []
    api_public_url: str = "http://localhost:3000"
    oauth_return_url: str = "http://localhost:5173/integrations/callback"
    gmail_label_ids: list[str] = []
    gmail_client_id: str | None = None
    gmail_client_secret: SecretStr | None = None
    classroom_client_id: str | None = None
    classroom_client_secret: SecretStr | None = None
    canvas_base_url: str | None = "https://northsouth.instructure.com"
    canvas_term_id: int | None = None
    canvas_client_id: str | None = None
    canvas_client_secret: SecretStr | None = None
    canvas_developer_pat: bool = False
    canvas_developer_ids: list[UUID] = []
    canvas_pat: SecretStr | None = None
    rds3_mock_port: int | None = None
    ai_provider: Literal["disabled", "synthetic", "gemini"] = "disabled"
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-2.5-flash"
    ai_daily_limit: int = 20
    upload_limit: int = 2 * 1024 * 1024

    @model_validator(mode="after")
    def safe_configuration(self):
        urls = [self.supabase_url, self.canvas_base_url]
        for url in filter(None, urls):
            parsed = urlsplit(url)
            local_supabase = (
                url == self.supabase_url
                and self.environment != "production"
                and parsed.scheme == "http"
                and parsed.hostname in {"localhost", "127.0.0.1"}
            )
            if (not local_supabase and parsed.scheme != "https") or (
                not parsed.hostname
                or parsed.username
                or parsed.password
                or parsed.query
                or parsed.fragment
                or parsed.path not in {"", "/"}
            ):
                raise ValueError("Provider URLs must be approved HTTPS origins")
        if self.gmail_client_id and self.gmail_client_id == self.classroom_client_id:
            raise ValueError("Gmail and Classroom require independent OAuth clients")
        for value in self.cors_origins:
            origin = urlsplit(value)
            if (
                origin.scheme not in {"http", "https"}
                or not origin.hostname
                or origin.username is not None
                or origin.path
                or origin.query
                or origin.fragment
                or "*" in value
            ):
                raise ValueError("CORS requires explicit origins")
        callback = urlsplit(self.oauth_return_url)
        api = urlsplit(self.api_public_url)
        for value in (callback, api):
            if (
                value.scheme not in {"http", "https"}
                or not value.hostname
                or value.username is not None
                or value.query
                or value.fragment
            ):
                raise ValueError("Invalid application URL")
        for key in self.credential_keys:
            Fernet(key.get_secret_value().encode())
        if (
            bool(self.gmail_client_id) != bool(self.gmail_client_secret)
            or (bool(self.classroom_client_id) != bool(self.classroom_client_secret))
            or bool(self.canvas_client_id) != bool(self.canvas_client_secret)
        ):
            raise ValueError("OAuth client ID and secret must be configured together")
        if self.environment == "production":
            if (
                self.demo_auth
                or self.canvas_developer_pat
                or self.canvas_pat
                or self.rds3_mock_port is not None
            ):
                raise ValueError("Development integrations are forbidden in production")
            if self.ai_provider == "synthetic":
                raise ValueError("Synthetic AI is forbidden in production")
            if not (self.supabase_url and self.database_url and self.credential_keys):
                raise ValueError("Production requires database, Supabase Auth and encryption keys")
            for dsn in (self.database_url, self.worker_database_url):
                if dsn:
                    try:
                        options = conninfo_to_dict(dsn.get_secret_value())
                    except (ProgrammingError, ValueError):
                        raise ValueError("Invalid production database connection string") from None
                    if options.get("sslmode") != "verify-full":
                        raise ValueError("Production database connections require sslmode=verify-full")
            if self.database_url == self.worker_database_url:
                raise ValueError("Use separate database logins")
            if any(
                urlsplit(url).scheme != "https"
                for url in [self.api_public_url, self.oauth_return_url, *self.cors_origins]
            ):
                raise ValueError("Production origins require HTTPS")
        if self.ai_provider == "gemini" and not self.gemini_api_key:
            raise ValueError("Gemini requires an API key")
        if self.rds3_mock_port is not None and not 1 <= self.rds3_mock_port <= 65535:
            raise ValueError("Invalid mock port")
        if not 1 <= self.ai_daily_limit <= 500 or not 1024 <= self.upload_limit <= 8 * 1024 * 1024:
            raise ValueError("Invalid operation limit")
        return self


DHAKA = ZoneInfo("Asia/Dhaka")
