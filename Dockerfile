FROM python:3.12-alpine

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apk upgrade --no-cache && addgroup -g 10001 -S obs && adduser -u 10001 -S -G obs obs
WORKDIR /app
COPY pyproject.toml LICENSE README.md ./
COPY src/ src/

RUN pip install --no-cache-dir . && chown -R obs:obs /app
USER 10001:10001
