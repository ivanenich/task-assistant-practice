from __future__ import annotations

import base64
import os
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return int(raw)


@dataclass(slots=True)
class Settings:
    telegram_bot_token: str
    app_password: str
    database_url: str
    timezone_name: str
    employees_path: Path
    storage_dir: Path
    gigachat_auth_key: str | None
    gigachat_client_id: str | None
    gigachat_client_secret: str | None
    gigachat_auth_url: str
    gigachat_base_url: str
    gigachat_scope: str
    gigachat_model: str
    gigachat_timeout_seconds: int
    gigachat_verify_ssl: bool
    smtp_host: str
    smtp_port: int
    smtp_username: str
    smtp_password: str
    smtp_sender_name: str
    smtp_sender_email: str
    smtp_starttls: bool
    smtp_use_ssl: bool
    smtp_dry_run: bool
    enable_voice: bool
    asr_model_size: str
    asr_device: str
    asr_compute_type: str

    @property
    def timezone(self) -> ZoneInfo:
        return ZoneInfo(self.timezone_name)

    @property
    def audio_storage_dir(self) -> Path:
        return self.storage_dir / "audio"

    def build_gigachat_authorization_key(self) -> str:
        if self.gigachat_auth_key:
            return self.gigachat_auth_key

        if not self.gigachat_client_id or not self.gigachat_client_secret:
            raise ValueError(
                "GigaChat credentials are missing. Set GIGACHAT_AUTH_KEY or "
                "both GIGACHAT_CLIENT_ID and GIGACHAT_CLIENT_SECRET."
            )

        raw = f"{self.gigachat_client_id}:{self.gigachat_client_secret}"
        encoded = base64.b64encode(raw.encode("utf-8")).decode("ascii")
        return encoded

    def validate(self) -> None:
        missing: list[str] = []
        if not self.telegram_bot_token:
            missing.append("TELEGRAM_BOT_TOKEN")
        if not self.app_password:
            missing.append("APP_PASSWORD")
        if not self.smtp_dry_run:
            if not self.smtp_host:
                missing.append("SMTP_HOST")
            if not self.smtp_sender_email:
                missing.append("SMTP_SENDER_EMAIL")
            if not self.smtp_username:
                missing.append("SMTP_USERNAME")
            if not self.smtp_password:
                missing.append("SMTP_PASSWORD")
        try:
            self.build_gigachat_authorization_key()
        except ValueError:
            missing.append(
                "GIGACHAT_AUTH_KEY or GIGACHAT_CLIENT_ID + GIGACHAT_CLIENT_SECRET"
            )

        if missing:
            joined = ", ".join(missing)
            raise ValueError(f"Missing required configuration: {joined}")


def load_settings(base_dir: Path | None = None) -> Settings:
    root = (base_dir or Path.cwd()).resolve()
    load_dotenv(root / ".env")

    default_db = root / "data" / "task_assistant.db"
    database_url = os.getenv("DATABASE_URL", f"sqlite+aiosqlite:///{default_db}")
    employees_path = Path(os.getenv("EMPLOYEES_PATH", root / "employees.json"))
    storage_dir = Path(os.getenv("STORAGE_DIR", root / "data"))

    return Settings(
        telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN", "").strip(),
        app_password=os.getenv("APP_PASSWORD", "").strip(),
        database_url=database_url,
        timezone_name=os.getenv("TIMEZONE", "Europe/Moscow").strip(),
        employees_path=employees_path.expanduser().resolve(),
        storage_dir=storage_dir.expanduser().resolve(),
        gigachat_auth_key=os.getenv("GIGACHAT_AUTH_KEY", "").strip() or None,
        gigachat_client_id=os.getenv("GIGACHAT_CLIENT_ID", "").strip() or None,
        gigachat_client_secret=os.getenv("GIGACHAT_CLIENT_SECRET", "").strip() or None,
        gigachat_auth_url=os.getenv(
            "GIGACHAT_AUTH_URL",
            "https://ngw.devices.sberbank.ru:9443/api/v2/oauth",
        ).strip(),
        gigachat_base_url=os.getenv(
            "GIGACHAT_BASE_URL", "https://gigachat.devices.sberbank.ru/api/v1"
        ).strip(),
        gigachat_scope=os.getenv("GIGACHAT_SCOPE", "GIGACHAT_API_PERS").strip(),
        gigachat_model=os.getenv("GIGACHAT_MODEL", "GigaChat-2").strip(),
        gigachat_timeout_seconds=_env_int("GIGACHAT_TIMEOUT_SECONDS", 60),
        gigachat_verify_ssl=_env_bool("GIGACHAT_VERIFY_SSL", True),
        smtp_host=os.getenv("SMTP_HOST", "").strip(),
        smtp_port=_env_int("SMTP_PORT", 587),
        smtp_username=os.getenv("SMTP_USERNAME", "").strip(),
        smtp_password=os.getenv("SMTP_PASSWORD", "").strip(),
        smtp_sender_name=os.getenv("SMTP_SENDER_NAME", "Task Assistant").strip(),
        smtp_sender_email=os.getenv("SMTP_SENDER_EMAIL", "").strip(),
        smtp_starttls=_env_bool("SMTP_STARTTLS", True),
        smtp_use_ssl=_env_bool("SMTP_USE_SSL", False),
        smtp_dry_run=_env_bool("SMTP_DRY_RUN", False),
        enable_voice=_env_bool("ENABLE_VOICE", True),
        asr_model_size=os.getenv("ASR_MODEL_SIZE", "small").strip(),
        asr_device=os.getenv("ASR_DEVICE", "cpu").strip(),
        asr_compute_type=os.getenv("ASR_COMPUTE_TYPE", "int8").strip(),
    )
