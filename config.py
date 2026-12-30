"""Configuration module - reads secrets from environment variables with st.secrets fallback.
All access is lazy (on first use) to allow entrypoint to create secrets.toml first."""
import os
import streamlit as st


def get_secret(key: str, default: str = "") -> str:
    """Get secret from environment variable first, then st.secrets."""
    env_val = os.getenv(key)
    if env_val:
        return env_val
    try:
        return st.secrets.get(key, default)
    except Exception:
        return default


def get_secret_bool(key: str, default: bool = False) -> bool:
    """Get secret as boolean."""
    val = get_secret(key, "").lower()
    if val in ("true", "1", "yes", "on"):
        return True
    if val in ("false", "0", "no", "off"):
        return False
    return default


# Lazy accessors - called on demand, not at import time
def BOT_NAME() -> str:
    return get_secret("BOT_NAME")


def BOT_TOKEN() -> str:
    return get_secret("BOT_TOKEN")


def APP_URL() -> str:
    return get_secret("APP_URL")


def DATABASE_URL() -> str:
    return get_secret("DATABASE_URL")


def AI_PROVIDER() -> str:
    return get_secret("AI_PROVIDER", "ollama")


def AI_MODEL() -> str:
    return get_secret("AI_MODEL", "llama3.1:8b")


def AI_API_KEY() -> str:
    return get_secret("AI_API_KEY")


def ROBOKASSA_LOGIN() -> str:
    return get_secret("ROBOKASSA_LOGIN")


def ROBOKASSA_PASSWORD1() -> str:
    return get_secret("ROBOKASSA_PASSWORD1")


def ROBOKASSA_PASSWORD2() -> str:
    return get_secret("ROBOKASSA_PASSWORD2")


def has_telegram_config() -> bool:
    """Check if Telegram bot is configured."""
    return bool(BOT_NAME() and BOT_TOKEN())


def has_ai_config() -> bool:
    """Check if AI provider is configured."""
    return bool(AI_PROVIDER() and AI_API_KEY())


def has_robokassa_config() -> bool:
    """Check if Robokassa is configured."""
    return bool(ROBOKASSA_LOGIN() and ROBOKASSA_PASSWORD1() and ROBOKASSA_PASSWORD2())