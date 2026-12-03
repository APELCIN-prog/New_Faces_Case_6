"""Конфигурация сервиса."""
import os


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

    # --- Правила ОСАГО ---
    MIN_DRIVER_AGE: int = 18  # ОСАГО оформляется с 18 лет


settings = Settings()
