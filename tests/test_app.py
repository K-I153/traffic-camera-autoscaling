"""Tests with fakes: no MinIO / RabbitMQ / Kubernetes needed."""
import importlib
import io
import json
import os
import sys

import pytest

ROOT = os.path.join(os.path.dirname(__file__), "..")
os.environ.update(MINIO_ROOT_USER="u", MINIO_ROOT_PASSWORD="p", RABBITMQ_DEFAULT_USER="r", RABBITMQ_DEFAULT_PASS="p",
                  INFERENCE_MODE="simulate", SIM_SERVICE_MS="5")


class FakeMinio:
    def __init__(self):
        self.objs = {}

    def put_object(self, bucket, key, data, length, content_type=None):
        self.objs[key] = data.read()

    def stat_object(self, bucket, key):
        from minio.error import S3Error
        if key not in self.objs:
            raise S3Error(None, "NoSuchKey", "x", "r", "id", "h")

    def get_object(self, bucket, key):
        class R:
            def __init__(s, d): s.d = d
            def read(s): return s.d
            def close(s): pass
            def release_conn(s): pass
        return R(self.objs[key])

    def bucket_exists(self, b): return True
    def make_bucket(self, b): pass


def load(name, path):
    sys.path.insert(0, os.path.join(ROOT, path))
    sys.modules.pop(name, None)
    return importlib.import_module(name)


def test_worker_processes_once_and_skips_duplicates():
    w = load("worker", "app/worker")
    w.minio_client = FakeMinio()
    w.minio_client.put_object("images", "incoming/a.jpg", io.BytesIO(b"x"), 1)
    msg = {"image_id": "a", "key": "incoming/a.jpg", "uploaded_at": __import__("time").time()}
    w.process(msg, redelivered=False)
    events = [k for k in w.minio_client.objs if k.startswith("events/a/")]
    assert len(events) == 1 and "results/a.json" in w.minio_client.objs
    res = json.loads(w.minio_client.objs["results/a.json"])
    assert res["latency_ok"] is True
    w.process(msg, redelivered=True)  # same message delivered again (e.g. after a worker crash before ack)
    assert len([k for k in w.minio_client.objs if k.startswith("events/a/")]) == 1  # NOT processed twice


def test_api_upload_stores_and_publishes():
    pytest.importorskip("httpx")
    api = load("main", "app/api")
    api.minio_client = FakeMinio()
    published = []
    api.publisher.publish = lambda payload: published.append(payload)
    from fastapi.testclient import TestClient
    c = TestClient(api.app)
    r = c.post("/upload", files={"file": ("a.jpg", b"\xff\xd8data", "image/jpeg")}, data={"image_id": "img1"})
    assert r.status_code == 202 and r.json()["image_id"] == "img1"
    assert "incoming/img1.jpg" in api.minio_client.objs
    assert published[0]["key"] == "incoming/img1.jpg"
    assert c.post("/upload", files={"file": ("a.jpg", b"", "image/jpeg")}).status_code == 400
    assert c.get("/healthz").status_code == 200


def test_api_returns_503_when_queue_down():
    pytest.importorskip("httpx")
    api = load("main", "app/api")
    api.minio_client = FakeMinio()
    def boom(_): raise RuntimeError("broker down")
    api.publisher.publish = boom
    from fastapi.testclient import TestClient
    r = TestClient(api.app).post("/upload", files={"file": ("a.jpg", b"abc", "image/jpeg")})
    assert r.status_code == 503  # the client knows the image was NOT accepted


def test_load_schedule_is_deterministic_and_has_waves():
    sys.path.insert(0, os.path.join(ROOT, "experiments"))
    import load_generator as lg
    a = lg.make_schedule(3, 20, 60, 8, 0.3, 42)
    assert a == lg.make_schedule(3, 20, 60, 8, 0.3, 42)
    in_first_wave = [t for t in a if 60 <= t < 80]
    quiet = [t for t in a if 0 <= t < 60]
    assert len(in_first_wave) > 5 * len(quiet) / 3  # a wave is much denser than the quiet phase
