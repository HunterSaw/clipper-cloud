import os
import streamlit as st

# Read secrets from environment variables (Railway) with fallback to st.secrets
def get_secret(key: str, default: str = "") -> str:
    """Get secret from env var first, then st.secrets."""
    env_val = os.getenv(key)
    if env_val:
        return env_val
    try:
        return st.secrets.get(key, default)
    except Exception:
        return default

BOT_NAME = get_secret("BOT_NAME")
BOT_TOKEN = get_secret("BOT_TOKEN")
APP_URL = get_secret("APP_URL")
AI_PROVIDER = get_secret("AI_PROVIDER", "ollama")
AI_MODEL = get_secret("AI_MODEL", "llama3.1:8b")
DATABASE_URL = get_secret("DATABASE_URL")

# Page config
st.set_page_config(
    page_title="✂ Clipper Cloud",
    page_icon="✂",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Custom CSS
st.markdown("""
<style>
.main-header { text-align: center; padding: 2rem 0; }
.hero-title { font-size: 3rem; font-weight: 700; background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); -webkit-background-clip: text; -webkit-text-fill-color: transparent; }
.hero-subtitle { font-size: 1.2rem; color: #666; margin-top: -1rem; }
.feature-card { padding: 1.5rem; border-radius: 12px; background: #f8f9fa; border: 1px solid #e9ecef; height: 100%; transition: transform 0.2s, box-shadow 0.2s; }
.feature-card:hover { transform: translateY(-4px); box-shadow: 0 8px 24px rgba(0,0,0,0.1); }
</style>
""", unsafe_allow_html=True)

def studio():
    """Main studio interface."""
    # Check required secrets
    missing = []
    for secret in ["BOT_NAME", "BOT_TOKEN"]:
        if not get_secret(secret):
            missing.append(secret)
    
    if missing:
        st.error(f"⚠️ Не заданы обязательные секреты: {', '.join(missing)}")
        st.info("Настройте переменные окружения в Railway: BOT_NAME, BOT_TOKEN, APP_URL, AI_PROVIDER, AI_MODEL, DATABASE_URL")
        return

    # Hero section
    st.markdown("""
    <div class="main-header">
        <h1 class="hero-title">✂ Clipper Cloud</h1>
        <p class="hero-subtitle">Создано для ваших лучших моментов</p>
    </div>
    """, unsafe_allow_html=True)

    # Features
    col1, col2, col3 = st.columns(3)
    with col1:
        st.markdown("""
        <div class="feature-card">
            <h3>🎬 Умная нарезка</h3>
            <p>Автоматическое обнаружение лучших моментов в видео с помощью AI</p>
        </div>
        """, unsafe_allow_html=True)
    with col2:
        st.markdown("""
        <div class="feature-card">
            <h3>🤖 Telegram бот</h3>
            <p>Отправляйте видео боту и получайте готовые клипы в чате</p>
        </div>
        """, unsafe_allow_html=True)
    with col3:
        st.markdown("""
        <div class="feature-card">
            <h3>☁️ Облачная обработка</h3>
            <p>Никаких установок — всё работает в браузере и облаке</p>
        </div>
        """, unsafe_allow_html=True)

    st.divider()

    # Bot info
    st.subheader("🤖 Статус бота")
    col1, col2 = st.columns(2)
    with col1:
        st.metric("Имя бота", BOT_NAME or "не задано")
    with col2:
        st.metric("Токен", "✅ задан" if BOT_TOKEN else "❌ не задан")

    # AI settings
    st.subheader("🧠 Настройки AI")
    col1, col2, col3 = st.columns(3)
    with col1:
        st.text_input("Провайдер", value=AI_PROVIDER, disabled=True)
    with col2:
        st.text_input("Модель", value=AI_MODEL, disabled=True)
    with col3:
        st.text_input("App URL", value=APP_URL or "не задан", disabled=True)

    # Database status
    st.subheader("🗄️ База данных")
    if DATABASE_URL:
        st.success("✅ Подключена")
    else:
        st.warning("⚠️ Не настроена")

    # Main functionality placeholder
    st.divider()
    st.subheader("📤 Загрузить видео для нарезки")
    uploaded = st.file_uploader("Выберите видеофайл", type=["mp4", "mov", "avi", "mkv"])
    if uploaded:
        st.video(uploaded)
        st.info("Функция обработки будет добавлена в следующих версиях")

if __name__ == "__main__":
    studio()