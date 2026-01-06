FROM python:3.11-slim

WORKDIR /app

# Playwright 설치를 위해 필요한 패키지
RUN apt-get update && apt-get install -y \
    wget \
    curl \
    gnupg \
    libnss3 \
    libatk1.0-0 \
    libatk-bridge2.0-0 \
    libcups2 \
    libdrm2 \
    libxkbcommon0 \
    libxcomposite1 \
    libxdamage1 \
    libxrandr2 \
    libgbm1 \
    libasound2 \
    libxshmfence1 \
    && rm -rf /var/lib/apt/lists/*

# requirements 경로를 프로젝트 루트 기준으로 복사
COPY scrapy_app/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Playwright 브라우저 설치
RUN playwright install --with-deps

# 프로젝트 전체 복사
COPY . /app/

ENV PYTHONPATH=/app
