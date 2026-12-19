"""Upload API: receives an image, stores it in MinIO, publishes a task to RabbitMQ.

Flow:  client --POST /upload--> API --1--> MinIO (incoming/<id>.jpg)
                                     --2--> RabbitMQ (queue image_tasks)
The API answers 202 only after BOTH steps succeeded (publisher confirms), so an
accepted image is never lost.
"""
import io
import json
import os
import threading
import time
import uuid
from contextlib import asynccontextmanager

import pika
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from minio import Minio

MINIO_ENDPOINT = os.getenv("MINIO_ENDPOINT", "minio.inference.svc.cluster.local:9000")
MINIO_USER = os.environ["MINIO_ROOT_USER"]
MINIO_PASSWORD = os.environ["MINIO_ROOT_PASSWORD"]
BUCKET = os.getenv("BUCKET", "images")

RABBIT_HOST = os.getenv("RABBITMQ_HOST", "rabbitmq.inference.svc.cluster.local")
RABBIT_USER = os.environ["RABBITMQ_DEFAULT_USER"]
RABBIT_PASSWORD = os.environ["RABBITMQ_DEFAULT_PASS"]
QUEUE = os.getenv("QUEUE", "image_tasks")

minio_client = Minio(MINIO_ENDPOINT, access_key=MINIO_USER, secret_key=MINIO_PASSWORD, secure=False)


class Publisher:
    """One RabbitMQ connection shared by the request threads, protected by a lock.
    It reconnects automatically if the broker restarts."""

    def __init__(self):
        self._lock = threading.Lock()
        self._conn = None
        self._ch = None

    def _connect(self):
        params = pika.ConnectionParameters(
            host=RABBIT_HOST,
            credentials=pika.PlainCredentials(RABBIT_USER, RABBIT_PASSWORD),
            heartbeat=30,
            blocked_connection_timeout=30,
        )
        self._conn = pika.BlockingConnection(params)
        self._ch = self._conn.channel()
        self._ch.queue_declare(queue=QUEUE, durable=True)  # survives broker restart
        self._ch.confirm_delivery()  # broker confirms the message is stored

    def publish(self, payload: dict):
        body = json.dumps(payload).encode()
        props = pika.BasicProperties(delivery_mode=2, content_type="application/json")  # persistent
        with self._lock:
            for attempt in (1, 2):  # second attempt = reconnect once
                try:
                    if self._conn is None or self._conn.is_closed or self._ch.is_closed:
                        self._connect()
                    self._ch.basic_publish("", QUEUE, body, props, mandatory=True)
                    return
                except Exception:
                    self._conn = None
                    if attempt == 2:
                        raise

    def check(self):
        with self._lock:
            if self._conn is None or self._conn.is_closed or self._ch.is_closed:
                self._connect()


publisher = Publisher()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Create the bucket if it does not exist yet (fresh clone => nothing to do by hand).
    for _ in range(30):
        try:
            if not minio_client.bucket_exists(BUCKET):
                minio_client.make_bucket(BUCKET)
            break
        except Exception:
            time.sleep(2)
    yield


app = FastAPI(title="Traffic camera upload API", lifespan=lifespan)


@app.get("/healthz")
def healthz():
    """Liveness: the process is alive."""
    return {"status": "ok"}


@app.get("/readyz")
def readyz():
    """Readiness: MinIO and RabbitMQ are reachable, so this pod can serve uploads."""
    try:
        minio_client.bucket_exists(BUCKET)
        publisher.check()
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"not ready: {exc}")
    return {"status": "ready"}


@app.post("/upload", status_code=202)
def upload(file: UploadFile = File(...), image_id: str = Form(default="")):
    """Store the image and enqueue a task. `image_id` is optional: a client that
    retries with the same id overwrites the same object (idempotent upload)."""
    image_id = image_id or uuid.uuid4().hex
    data = file.file.read()
    if not data:
        raise HTTPException(status_code=400, detail="empty file")
    uploaded_at = time.time()
    key = f"incoming/{image_id}.jpg"
    try:
        minio_client.put_object(BUCKET, key, io.BytesIO(data), len(data),
                                content_type=file.content_type or "image/jpeg")
        publisher.publish({"image_id": image_id, "key": key, "uploaded_at": uploaded_at})
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"storage or queue unavailable: {exc}")
    return {"image_id": image_id, "uploaded_at": uploaded_at}
