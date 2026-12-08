# app/api/main.py
import json
import logging
import os
import threading
import uuid

import boto3
import pika
from botocore.exceptions import ClientError
from fastapi import FastAPI, File, HTTPException, UploadFile

logger = logging.getLogger("upload-api")
app = FastAPI(title="Traffic Camera Upload API")

MINIO_ENDPOINT = os.getenv("MINIO_ENDPOINT", "localhost:9000")
MINIO_ACCESS_KEY = os.getenv("MINIO_ACCESS_KEY", "minioadmin")
MINIO_SECRET_KEY = os.getenv("MINIO_SECRET_KEY", "minioadmin")
MINIO_BUCKET = os.getenv("MINIO_BUCKET", "traffic-images")

RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "localhost")
RABBITMQ_USER = os.getenv("RABBITMQ_USER", "guest")
RABBITMQ_PASSWORD = os.getenv("RABBITMQ_PASSWORD", "guest")
RABBITMQ_QUEUE = os.getenv("RABBITMQ_QUEUE", "task_queue")

# One reusable S3 client (boto3 clients are thread-safe)
s3 = boto3.client(
    "s3",
    endpoint_url=f"http://{MINIO_ENDPOINT}",
    aws_access_key_id=MINIO_ACCESS_KEY,
    aws_secret_access_key=MINIO_SECRET_KEY,
    region_name="us-east-1",
)

_bucket_ready = False
_mq_local = threading.local()  # pika connections are NOT thread-safe -> one per thread


def ensure_bucket():
    global _bucket_ready
    if _bucket_ready:
        return
    try:
        s3.head_bucket(Bucket=MINIO_BUCKET)
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") in ("404", "NoSuchBucket"):
            s3.create_bucket(Bucket=MINIO_BUCKET)
        else:
            raise
    _bucket_ready = True


def get_channel():
    conn = getattr(_mq_local, "conn", None)
    ch = getattr(_mq_local, "ch", None)
    if conn is None or conn.is_closed or ch is None or ch.is_closed:
        conn = pika.BlockingConnection(
            pika.ConnectionParameters(
                host=RABBITMQ_HOST,
                credentials=pika.PlainCredentials(RABBITMQ_USER, RABBITMQ_PASSWORD),
                heartbeat=60,
            )
        )
        ch = conn.channel()
        ch.queue_declare(queue=RABBITMQ_QUEUE, durable=True)
        ch.confirm_delivery()  # raises if the broker doesn't confirm
        _mq_local.conn, _mq_local.ch = conn, ch
    return ch


def publish_message(message: dict):
    try:
        ch = get_channel()
        ch.basic_publish(
            exchange="",
            routing_key=RABBITMQ_QUEUE,
            body=json.dumps(message),
            properties=pika.BasicProperties(delivery_mode=2),
            mandatory=True,
        )
    except Exception:
        _mq_local.conn = _mq_local.ch = None  # force reconnect next time
        raise


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.post("/upload")
def upload_image(file: UploadFile = File(...)):
    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="Only image files are allowed.")

    object_name = f"{uuid.uuid4()}_{file.filename}"
    try:
        ensure_bucket()
        s3.upload_fileobj(
            file.file, MINIO_BUCKET, object_name,
            ExtraArgs={"ContentType": file.content_type},
        )
        publish_message({
            "bucket": MINIO_BUCKET,
            "object_name": object_name,
            "filename": file.filename,
            "content_type": file.content_type,
        })
        return {"message": "queued", "bucket": MINIO_BUCKET,
                "object_name": object_name, "queue": RABBITMQ_QUEUE}
    except Exception:
        logger.exception("Upload failed")
        raise HTTPException(status_code=500, detail="Upload failed")
    finally:
        file.file.close()
