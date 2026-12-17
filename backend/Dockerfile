FROM python:3.13-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OMP_THREAD_LIMIT=1
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-ara tesseract-ocr-eng fonts-dejavu-core fonts-noto-core && rm -rf /var/lib/apt/lists/*
WORKDIR /workspace
COPY backend/requirements-dev.lock .
RUN pip install --no-cache-dir -r requirements-dev.lock
COPY backend .
COPY tools /workspace/tools
COPY fixtures /workspace/fixtures
ENV INVOICEFLOW_DATA=/data INVOICEFLOW_DEMO=/workspace/fixtures/demo.zip
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
