# Quayt - Production Dockerfile
#
# Multi-stage olmadan, sade ve okunabilir tutuldu.
# İlk dağıtımda hız > optimizasyon. Sonra multi-stage'e geçilebilir.

FROM python:3.11-slim

# Sistem paketleri — bcrypt için build-essential, psycopg2 için libpq-dev
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Çalışma dizini
WORKDIR /app

# Bağımlılıklar önce kopyalanır → cache layer
# requirements.txt değişmediği sürece bu katman yeniden kurulmaz
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Uygulama kodu
COPY app/ ./app/

# Alembic migration dosyalari (production migration icin gerekli)
COPY alembic.ini ./
COPY alembic/ ./alembic/

# Sağlık kontrolü endpoint'i için curl
HEALTHCHECK --interval=30s --timeout=10s --start-period=10s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

# Uygulama 8000 portunda dinler
EXPOSE 8000

# Production için uvicorn (geliştirmede --reload yok!)
# Worker sayısı: 2 vCPU için 2-4 önerilir, başlangıçta 2 yeterli
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", "--proxy-headers", "--forwarded-allow-ips", "*"]
