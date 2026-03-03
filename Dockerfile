FROM python:3.12-slim

# System deps for Playwright Chromium
RUN apt-get update && apt-get install -y --no-install-recommends \
    libnss3 libatk1.0-0 libatk-bridge2.0-0 libcups2 libdrm2 \
    libxkbcommon0 libxcomposite1 libxdamage1 libxrandr2 libgbm1 \
    libpango-1.0-0 libcairo2 libasound2 libxshmfence1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Copy source and setup.py, then install
COPY setup.py setup.cfg ./
COPY autozee/ ./autozee/
RUN pip install --no-cache-dir . && \
    playwright install chromium && \
    playwright install-deps chromium

# Copy everything else (tests, docs, configs)
COPY . .

# Create data directory and non-root user
RUN mkdir -p /app/data && \
    useradd -m appuser && \
    chown -R appuser:appuser /app/data
USER appuser

EXPOSE 8000
