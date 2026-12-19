"""Samples every INTERVAL seconds: queue length and worker replicas. Stop it with Ctrl+C / SIGTERM.
Output CSV columns: ts, queue_messages, replicas (pods that exist), ready_replicas.
worker-minutes = integral of `replicas` over time (see analyze.py)."""
import argparse
import csv
import json
import signal
import subprocess
import time

NS = "inference"
running = True
signal.signal(signal.SIGTERM, lambda *_: globals().update(running=False))
signal.signal(signal.SIGINT, lambda *_: globals().update(running=False))


def sh(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=20).stdout


def queue_len():
    out = sh(["kubectl", "-n", NS, "exec", "rabbitmq-0", "--", "rabbitmqctl", "-q", "list_queues",
              "name", "messages", "--formatter", "json"])
    try:
        for q in json.loads(out[out.index("["):]):
            if q["name"] == "image_tasks":
                return int(q["messages"])
    except Exception:
        pass
    return -1


def replicas():
    try:
        st = json.loads(sh(["kubectl", "-n", NS, "get", "deploy", "worker", "-o", "json"]))["status"]
        return st.get("replicas", 0), st.get("readyReplicas", 0)
    except Exception:
        return -1, -1


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--interval", type=float, default=5)
    a = ap.parse_args()
    with open(a.out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["ts", "queue_messages", "replicas", "ready_replicas"])
        while running:
            r, rr = replicas()
            w.writerow([round(time.time(), 2), queue_len(), r, rr])
            f.flush()
            time.sleep(a.interval)
