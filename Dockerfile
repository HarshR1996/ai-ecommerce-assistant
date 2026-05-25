FROM python:3.11-slim

# libpq-dev: asyncpg C extensions  gcc: compile any C deps
RUN apt-get update \
    && apt-get install -y --no-install-recommends gcc libpq-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Non-root user — owned by appuser
RUN useradd -m -u 1001 appuser \
    && mkdir -p /app/storage \
    && chmod +x scripts/entrypoint.sh \
    && chown -R appuser:appuser /app

USER appuser

EXPOSE 8000

ENTRYPOINT ["scripts/entrypoint.sh"]
CMD ["api"]
