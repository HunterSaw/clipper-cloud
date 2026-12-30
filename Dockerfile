# Clipper Cloud - Production Dockerfile
FROM python:3.11-slim

# System dependencies: ffmpeg, yt-dlp deps, OpenCV deps, build tools
# libgl1-mesa-glx renamed to libgl1 in Debian trixie
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    libsm6 libxext6 libxrender-dev libglib2.0-0 libgl1 \
    curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies first (cache layer)
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY . .

# Create non-root user
RUN useradd -m -u 1000 appuser && chown -R appuser:appuser /app

# Create entrypoint script that generates secrets.toml from env vars
RUN cat > /entrypoint.sh << 'EOF'
#!/bin/bash
set -e

# Generate Streamlit secrets.toml from environment variables
mkdir -p /home/appuser/.streamlit /app/.streamlit

cat > /home/appuser/.streamlit/secrets.toml << SECRETS_EOF
# Generated from Railway environment variables
BOT_NAME = "${BOT_NAME:-}"
BOT_TOKEN = "${BOT_TOKEN:-}"
APP_URL = "${APP_URL:-}"
AI_PROVIDER = "${AI_PROVIDER:-ollama}"
AI_MODEL = "${AI_MODEL:-llama3.1:8b}"
DATABASE_URL = "${DATABASE_URL:-}"
AI_API_KEY = "${AI_API_KEY:-}"
ROBOKASSA_LOGIN = "${ROBOKASSA_LOGIN:-}"
ROBOKASSA_PASSWORD1 = "${ROBOKASSA_PASSWORD1:-}"
ROBOKASSA_PASSWORD2 = "${ROBOKASSA_PASSWORD2:-}"
SECRETS_EOF

# Also create in /app/.streamlit as fallback
cp /home/appuser/.streamlit/secrets.toml /app/.streamlit/secrets.toml

# Fix ownership
chown -R appuser:appuser /home/appuser/.streamlit /app/.streamlit

# Execute the original command as appuser
exec gosu appuser "$@"
EOF
chmod +x /entrypoint.sh

# Install gosu for proper user switching
RUN apt-get update && apt-get install -y --no-install-recommends gosu && rm -rf /var/lib/apt/lists/*

# Streamlit config
ENV STREAMLIT_SERVER_PORT=8501 \
    STREAMLIT_SERVER_ADDRESS=0.0.0.0 \
    STREAMLIT_SERVER_HEADLESS=true \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false \
    STREAMLIT_SERVER_MAX_UPLOAD_SIZE=1024 \
    PYTHONUNBUFFERED=1

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD curl -f http://localhost:8501/_stcore/health || exit 1

EXPOSE 8501

ENTRYPOINT ["/entrypoint.sh"]
CMD ["streamlit", "run", "cloud_app.py", "--server.port=8501", "--server.address=0.0.0.0"]