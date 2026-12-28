FROM node:22-alpine AS frontend-builder
WORKDIR /app/web
COPY web/package*.json ./
RUN npm ci
COPY web/ .
RUN npm run build

FROM python:3.12-slim
WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt pyproject.toml README.md ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
COPY --from=frontend-builder /app/aegis_os/static /app/aegis_os/static

RUN pip install --no-cache-dir -e .

# Writable app folders must belong to the runtime user.
RUN useradd --create-home --uid 10001 aegis \
    && mkdir -p /app/.aegis /app/workspaces /workspace \
    && chown -R aegis:aegis /app /workspace
USER aegis

ENV PYTHONUNBUFFERED=1
ENV PYTHONUTF8=1
ENV AEGIS_WORKSPACE=/workspace
VOLUME ["/workspace", "/app/.aegis"]

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
    CMD curl -f http://localhost:8000/healthz || exit 1

ENTRYPOINT ["aegis"]
CMD ["server", "--host", "0.0.0.0", "--port", "8000"]
