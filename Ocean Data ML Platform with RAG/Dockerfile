FROM python:3.11-slim

# curl is for the HEALTHCHECK below; without it the check can never pass and
# the container reports unhealthy forever.
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app app
COPY configs configs
COPY scripts scripts

ENV PYTHONUNBUFFERED=1

# Runs unprivileged. The volumes mounted by docker-compose are written to at
# runtime, so the directories have to be owned by this user, not root.
RUN useradd --create-home --uid 1000 ocean \
    && mkdir -p /app/data /app/artifacts \
    && chown -R ocean:ocean /app
USER ocean

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=90s --retries=3 \
    CMD curl -fsS http://localhost:8000/health || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
