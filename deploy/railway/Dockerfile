FROM node:22-bookworm-slim AS shop
WORKDIR /shop
ENV NEXT_TELEMETRY_DISABLED=1
COPY DataGhor-helper/package*.json ./
RUN npm ci --no-audit --no-fund
COPY DataGhor-helper/ .
RUN npm run build

FROM caddy:2-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0 AS gateway
FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1 PATH="/app/.venv/bin:/usr/lib/postgresql/17/bin:$PATH"
RUN apt-get update && apt-get install -y --no-install-recommends fonts-noto-core tesseract-ocr tesseract-ocr-eng tesseract-ocr-ben && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir uv==0.10.7 && useradd --system --no-create-home dataghor
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen
RUN mkdir -p /etc/postgresql-common && echo 'create_main_cluster = false' > /etc/postgresql-common/createcluster.conf && apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends postgresql-17 redis-server && rm -rf /var/lib/apt/lists/*
COPY --from=gateway /usr/bin/caddy /usr/local/bin/
COPY --from=shop /usr/local/bin/node /usr/local/bin/
COPY --from=shop --chown=dataghor:dataghor /shop/.next/standalone /shop/
COPY --from=shop --chown=dataghor:dataghor /shop/.next/static /shop/.next/static
COPY --from=shop --chown=dataghor:dataghor /shop/public /shop/public
COPY backend/ .
COPY Caddyfile classroom.py fixture.py ./
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOME=/tmp
CMD ["python", "classroom.py"]
