"""Configuration module - reads secrets from st.secrets (Streamlit Cloud) with os.getenv fallback."""
import os
import streamlit as st


def get_secret(key: str, default: str = "") -> str:
    """Get secret from st.secrets first (Streamlit Cloud), then os.getenv fallback."""
    try:
        val = st.secrets.get(key)
        if val:
            return val
    except Exception:
        pass
    return os.getenv(key, default)


def get_secret_bool(key: str, default: bool = False) -> bool:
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
    return bool(BOT_NAME() and BOT_TOKEN())


def has_ai_config() -> bool:
    return bool(AI_PROVIDER() and AI_API_KEY())


def has_robokassa_config() -> bool:
    return bool(ROBOKASSA_LOGIN() and ROBOKASSA_PASSWORD1() and ROBOKASSA_PASSWORD2())


# Dict-like wrapper for legacy code that expects secrets.get(key) or secrets["key"]
class SecretsDict:
    def __init__(self, getter):
        self._getter = getter
    
    def get(self, key, default=""):
        return self._getter(key, default)
    
    def __getitem__(self, key):
        val = self._getter(key)
        if val is None or val == "":
            raise KeyError(key)
        return val
    
    def __contains__(self, key):
        val = self._getter(key)
        return val is not None and val != ""


# Pre-built instance for backward compatibility
secrets = SecretsDict(get_secret)