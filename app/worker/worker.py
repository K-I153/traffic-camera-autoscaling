"""Inference worker: consumes tasks from RabbitMQ, runs a detector, stores the result.

Exactly-once *effect* (RabbitMQ itself only gives at-least-once delivery):
  1. the message is acknowledged only AFTER the result is stored in MinIO;
  2. before working, the worker checks whether results/<image_id>.json already
     exists; if yes it just acks (a redelivered duplicate does no second work);
  3. every real processing writes an event object events/<image_id>/<pod>-<ts>.json,
     so the experiments can COUNT how many times each image was really processed.

INFERENCE_MODE=yolo      real YOLOv8n (ultralytics) on CPU
INFERENCE_MODE=simulate  CPU-bound busy loop of SIM_SERVICE_MS milliseconds (no model needed)
"""
import io
import json
import os
import signal
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pika
from minio import Minio
from minio.error import S3Error

MINIO_ENDPOINT = os.getenv("MINIO_ENDPOINT", "minio.inference.svc.cluster.local:9000")
BUCKET = os.getenv("BUCKET", "images")
RABBIT_HOST = os.getenv("RABBITMQ_HOST", "rabbitmq.inference.svc.cluster.local")
QUEUE = os.getenv("QUEUE", "image_tasks")
LATENCY_TARGET_S = float(os.getenv("LATENCY_TARGET_S", "5"))
INFERENCE_MODE = os.getenv("INFERENCE_MODE", "yolo")
SIM_SERVICE_MS = float(os.getenv("SIM_SERVICE_MS", "400"))
POD = os.getenv("HOSTNAME", socket.gethostname())

stop = threading.Event()
state = {"consuming": False}


def log(**kw):
    print(json.dumps({"ts": time.time(), "pod": POD, **kw}), flush=True)


# ----------------------------------------------------------------- inference
_model = None


def load_model():
    global _model
    if INFERENCE_MODE == "yolo":
        import torch
        torch.set_num_threads(1)  # 1 CPU thread per worker => scaling out is what adds capacity
        from ultralytics import YOLO
        _model = YOLO(os.getenv("YOLO_WEIGHTS", "yolov8n.pt"))
        _model.predict(__import__("numpy").zeros((640, 640, 3), dtype="uint8"), verbose=False)  # warm-up


VEHICLE_CLASSES = {"car", "motorcycle", "bus", "truck", "bicycle"}


def infer(image_bytes: bytes) -> dict:
    if INFERENCE_MODE == "simulate":
        end = time.perf_counter() + SIM_SERVICE_MS / 1000.0
        x = 0
        while time.perf_counter() < end:  # burn CPU so that CPU-based HPA reacts
            x += 1
        return {"vehicles": 0, "mode": "simulate"}
    from PIL import Image
    img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    res = _model.predict(img, verbose=False, device="cpu")[0]
    names = res.names
    labels = [names[int(c)] for c in res.boxes.cls.tolist()]
    return {"vehicles": sum(1 for l in labels if l in VEHICLE_CLASSES), "objects": len(labels), "mode": "yolo"}


# ------------------------------------------------------------------ storage
minio_client = Minio(MINIO_ENDPOINT, access_key=os.environ["MINIO_ROOT_USER"],
                     secret_key=os.environ["MINIO_ROOT_PASSWORD"], secure=False)


def put_json(key: str, obj: dict):
    data = json.dumps(obj).encode()
    minio_client.put_object(BUCKET, key, io.BytesIO(data), len(data), content_type="application/json")


def result_exists(image_id: str) -> bool:
    try:
        minio_client.stat_object(BUCKET, f"results/{image_id}.json")
        return True
    except S3Error as exc:
        if exc.code in ("NoSuchKey", "NoSuchObject", "NotFound"):
            return False
        raise


def process(msg: dict, redelivered: bool):
    image_id = msg["image_id"]
    if result_exists(image_id):  # duplicate delivery: nothing to redo
        log(event="duplicate_skipped", image_id=image_id)
        return
    started = time.time()
    obj = minio_client.get_object(BUCKET, msg["key"])
    try:
        data = obj.read()
    finally:
        obj.close()
        obj.release_conn()
    detections = infer(data)
    finished = time.time()
    latency = finished - msg["uploaded_at"]
    record = {
        "image_id": image_id, "uploaded_at": msg["uploaded_at"], "started_at": started,
        "finished_at": finished, "latency_s": latency, "latency_ok": latency <= LATENCY_TARGET_S,
        "pod": POD, "redelivered": redelivered, **detections,
    }
    put_json(f"events/{image_id}/{POD}-{int(finished * 1000)}.json", record)  # one per real processing
    put_json(f"results/{image_id}.json", record)  # the result itself
    log(event="processed", image_id=image_id, latency_s=round(latency, 3), latency_ok=record["latency_ok"])


# ------------------------------------------------------------------- health
class Health(BaseHTTPRequestHandler):
    def do_GET(self):
        ok = (self.path == "/healthz") or (self.path == "/readyz" and state["consuming"])
        self.send_response(200 if ok else 503)
        self.end_headers()
        self.wfile.write(b"ok" if ok else b"not ready")

    def log_message(self, *a):
        pass


def serve_health():
    HTTPServer(("0.0.0.0", 8080), Health).serve_forever()


# --------------------------------------------------------------------- main
def consume_forever():
    params = pika.ConnectionParameters(
        host=RABBIT_HOST,
        credentials=pika.PlainCredentials(os.environ["RABBITMQ_DEFAULT_USER"], os.environ["RABBITMQ_DEFAULT_PASS"]),
        heartbeat=120,
    )
    conn = pika.BlockingConnection(params)
    ch = conn.channel()
    ch.queue_declare(queue=QUEUE, durable=True)
    ch.basic_qos(prefetch_count=1)  # one task at a time per worker => queue length is meaningful
    state["consuming"] = True
    log(event="worker_started", mode=INFERENCE_MODE)
    for method, _props, body in ch.consume(QUEUE, inactivity_timeout=1):
        if stop.is_set():
            break
        if method is None:
            continue
        try:
            process(json.loads(body), method.redelivered)
            ch.basic_ack(method.delivery_tag)  # ack only after the result is stored
        except Exception as exc:
            log(event="error", error=str(exc))
            if method.redelivered:  # second failure: give up on this message
                try:
                    msg = json.loads(body)
                    put_json(f"results/{msg['image_id']}.json", {"image_id": msg["image_id"], "error": str(exc)})
                except Exception:
                    pass
                ch.basic_ack(method.delivery_tag)
            else:
                ch.basic_nack(method.delivery_tag, requeue=True)
    state["consuming"] = False
    conn.close()


def main():
    signal.signal(signal.SIGTERM, lambda *_: stop.set())  # finish current task, then exit
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    threading.Thread(target=serve_health, daemon=True).start()
    load_model()
    while not stop.is_set():
        try:
            consume_forever()
        except (pika.exceptions.AMQPError, OSError) as exc:
            state["consuming"] = False
            log(event="broker_unavailable", error=str(exc))
            time.sleep(3)


if __name__ == "__main__":
    main()
