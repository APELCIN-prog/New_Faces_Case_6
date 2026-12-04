"""Конфигурация сервиса."""
import os
from pathlib import Path
from typing import Optional

_DEFAULT_ENV_PATH = Path(__file__).resolve().parents[2] / ".env"


def _load_dotenv(dotenv_path: Optional[Path] = None) -> None:
    """Подгружает локальный .env без внешних зависимостей (переменные ОС имеют приоритет)."""
    path = dotenv_path if dotenv_path is not None else _DEFAULT_ENV_PATH
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key:
            os.environ.setdefault(key, value)


_load_dotenv()


class Settings:
    app_name = "Insurance Parser Demo API"
    api_version = "v1"

    # --- GigaChat (инструменты кейса) ---
    gigachat_api_key: str = os.getenv("GIGACHAT_API_KEY", "")
    gigachat_scope: str = os.getenv("GIGACHAT_SCOPE", "GIGACHAT_API_PERS")
    gigachat_oauth_url: str = os.getenv(
        "GIGACHAT_OAUTH_URL", "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
    )
    gigachat_base_url: str = os.getenv(
        "GIGACHAT_BASE_URL", "https://gigachat.devices.sberbank.ru/api/v1"
    )
    gigachat_model: str = os.getenv("GIGACHAT_MODEL", "GigaChat")
    # Демо: проверку SSL можно отключить (российский корневой CA Минцифры).
    # Для прода: установить russian_trusted_root_ca.cer в хранилище доверия
    # и выставить GIGACHAT_VERIFY_SSL=true.
    gigachat_verify_ssl: bool = os.getenv("GIGACHAT_VERIFY_SSL", "false").lower() == "true"


settings = Settings()
