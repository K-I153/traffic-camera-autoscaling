FROM python:3.12-slim
# INSTALL_YOLO=1 (default) installs the real model; INSTALL_YOLO=0 builds a light image (simulate mode, CI).
ARG INSTALL_YOLO=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt requirements-yolo.txt ./
RUN pip install --no-cache-dir -r requirements.txt
RUN if [ "$INSTALL_YOLO" = "1" ]; then \
      pip install --no-cache-dir torch torchvision --index-url https://download.pytorch.org/whl/cpu && \
      pip install --no-cache-dir -r requirements-yolo.txt && \
      python -c "from ultralytics import YOLO; YOLO('yolov8n.pt')"; \
    fi
COPY worker.py .
RUN useradd -u 10001 -m appuser && chown -R appuser /app
USER 10001
EXPOSE 8080
CMD ["python", "worker.py"]
