"""Configuration module - reads secrets from environment variables with st.secrets fallback."""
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


# Convenience exports for common secrets
BOT_NAME = get_secret("BOT_NAME")
BOT_TOKEN = get_secret("BOT_TOKEN")
APP_URL = get_secret("APP_URL")
DATABASE_URL = get_secret("DATABASE_URL")
AI_PROVIDER = get_secret("AI_PROVIDER", "ollama")
AI_MODEL = get_secret("AI_MODEL", "llama3.1:8b")
AI_API_KEY = get_secret("AI_API_KEY")
ROBOKASSA_LOGIN = get_secret("ROBOKASSA_LOGIN")
ROBOKASSA_PASSWORD1 = get_secret("ROBOKASSA_PASSWORD1")
ROBOKASSA_PASSWORD2 = get_secret("ROBOKASSA_PASSWORD2")


def has_telegram_config() -> bool:
    """Check if Telegram bot is configured."""
    return bool(BOT_NAME and BOT_TOKEN)


def has_ai_config() -> bool:
    """Check if AI provider is configured."""
    return bool(AI_PROVIDER and AI_API_KEY)


def has_robokassa_config() -> bool:
    """Check if Robokassa is configured."""
    return bool(ROBOKASSA_LOGIN and ROBOKASSA_PASSWORD1 and ROBOKASSA_PASSWORD2)