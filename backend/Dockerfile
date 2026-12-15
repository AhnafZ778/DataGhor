FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1 PATH="/app/.venv/bin:$PATH"
RUN apt-get update && apt-get install -y --no-install-recommends fonts-noto-core tesseract-ocr tesseract-ocr-eng tesseract-ocr-ben && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir uv==0.10.7 && useradd --system --no-create-home dataghor
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen
COPY . .
USER dataghor
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0"]
