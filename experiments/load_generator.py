"""Replays the SAME traffic waves against the upload API (fixed random seed => identical input for every strategy).

Pattern (period = WAVE_S + QUIET_S):  quiet trickle  ->  wave (high rate)  ->  quiet trickle ...
Example: python experiments/load_generator.py --url http://localhost:8000 --tag fixed-r1 --out sent.csv
"""
import argparse
import csv
import io
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import requests
from PIL import Image


def make_schedule(waves, wave_s, quiet_s, wave_rate, base_rate, seed):
    """Returns the sorted list of send offsets (seconds from start). Poisson arrivals, rate depends on the phase."""
    rng = random.Random(seed)
    period = wave_s + quiet_s
    total = quiet_s + waves * period  # starts with a quiet phase
    t, offsets = 0.0, []
    while t < total:
        in_wave = ((t - quiet_s) % period) < wave_s and t >= quiet_s
        rate = wave_rate if in_wave else base_rate
        t += rng.expovariate(rate)
        if t < total:
            offsets.append(t)
    return offsets


def synthetic_image(seed=0, size=640):
    rng = random.Random(seed)
    img = Image.new("RGB", (size, size), (90, 90, 90))
    px = img.load()
    for _ in range(4000):
        px[rng.randrange(size), rng.randrange(size)] = (rng.randrange(256),) * 3
    buf = io.BytesIO()
    img.save(buf, "JPEG")
    return buf.getvalue()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--url", default="http://localhost:8000")
    p.add_argument("--tag", required=True, help="prefix of the image ids, e.g. cpu-r2")
    p.add_argument("--out", default="sent.csv")
    p.add_argument("--image", help="a real traffic photo (jpg); default = synthetic image")
    p.add_argument("--waves", type=int, default=3)
    p.add_argument("--wave-s", type=float, default=20)
    p.add_argument("--quiet-s", type=float, default=60)
    p.add_argument("--wave-rate", type=float, default=6.0, help="images/second during a wave")
    p.add_argument("--base-rate", type=float, default=0.3, help="images/second between waves")
    p.add_argument("--seed", type=int, default=42)
    a = p.parse_args()

    payload = open(a.image, "rb").read() if a.image else synthetic_image()
    offsets = make_schedule(a.waves, a.wave_s, a.quiet_s, a.wave_rate, a.base_rate, a.seed)
    print(f"{len(offsets)} images to send over {offsets[-1]:.0f}s")
    rows, lock = [], threading.Lock()
    session = requests.Session()
    session.mount("http://", requests.adapters.HTTPAdapter(pool_maxsize=64))

    def send(i, offset):
        image_id = f"{a.tag}-{i:04d}"
        t0 = time.time()
        status = "error:none"
        for attempt in range(4):  # the local port-forward can drop for ~1 s; a refused connection is retried
            try:
                r = session.post(f"{a.url}/upload", files={"file": ("img.jpg", payload, "image/jpeg")},
                                 data={"image_id": image_id}, timeout=30)
                status = r.status_code
                break
            except Exception as exc:
                status = f"error:{type(exc).__name__}"
                time.sleep(0.5)
        with lock:
            rows.append((image_id, offset, t0, time.time() - t0, status))

    start = time.time()
    with ThreadPoolExecutor(max_workers=64) as pool:
        for i, off in enumerate(offsets):
            delay = start + off - time.time()
            if delay > 0:
                time.sleep(delay)
            pool.submit(send, i, off)
    rows.sort()
    with open(a.out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["image_id", "offset_s", "sent_at", "upload_s", "http_status"])
        w.writerows(rows)
    ok = sum(1 for r in rows if r[4] == 202)
    print(f"done: {ok}/{len(rows)} accepted (HTTP 202)")


if __name__ == "__main__":
    main()
