FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Run as an ordinary user, not root (R6). Uploaded files live in /app/media, a volume.
RUN useradd --create-home --uid 10001 app && mkdir -p /app/media /app/.cache && chown -R app:app /app/media /app/.cache
USER app

EXPOSE 8000

# Production: the API. Run the same image with "sh start.sh jobs" for background jobs (see start.sh).
# Local docker-compose overrides this with runserver.
CMD ["sh", "start.sh", "web"]
