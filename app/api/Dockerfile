FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Install dependencies first so Docker caches this layer
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY main.py .

# Run as non-root
RUN useradd --create-home appuser
USER appuser

EXPOSE 8000

# One process per container: Kubernetes scales by adding pods, not workers
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
