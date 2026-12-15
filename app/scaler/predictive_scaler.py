"""Predictive autoscaler: forecasts the arrival rate and sets the worker replicas BEFORE the wave.

Every POLL_S seconds:
  1. read from the RabbitMQ management API: backlog (messages) and the cumulative publish count;
  2. arrival rate = difference of the publish count / elapsed time;
  3. update the forecaster, predict the rate HORIZON_S seconds ahead;
  4. replicas = ceil((forecast + backlog/DRAIN_WINDOW_S) * SERVICE_TIME_S / TARGET_UTIL), clamped;
  5. patch the Deployment `worker` (scale up immediately, scale down with a stabilisation window).
"""
import json
import os
import time

import requests
from kubernetes import client, config

from forecast import HoltForecaster, ScaleDownStabilizer, SeasonalNaiveForecaster, replicas_needed

NAMESPACE = os.getenv("NAMESPACE", "inference")
TARGET = os.getenv("TARGET_DEPLOYMENT", "worker")
QUEUE = os.getenv("QUEUE", "image_tasks")
MGMT = os.getenv("RABBITMQ_MGMT", "http://rabbitmq.inference.svc.cluster.local:15672")
USER, PASSWORD = os.environ["RABBITMQ_DEFAULT_USER"], os.environ["RABBITMQ_DEFAULT_PASS"]

POLL_S = float(os.getenv("POLL_S", "5"))
HORIZON_S = float(os.getenv("HORIZON_S", "30"))          # how far ahead we forecast (>= pod start-up time)
SERVICE_TIME_S = float(os.getenv("SERVICE_TIME_S", "0.5"))  # seconds of CPU per image, measured by Person C
TARGET_UTIL = float(os.getenv("TARGET_UTIL", "0.7"))
DRAIN_WINDOW_S = float(os.getenv("DRAIN_WINDOW_S", "20"))
MIN_R, MAX_R = int(os.getenv("MIN_REPLICAS", "2")), int(os.getenv("MAX_REPLICAS", "8"))
DOWN_WINDOW_S = float(os.getenv("DOWN_WINDOW_S", "60"))
FORECAST = os.getenv("FORECAST", "holt")                 # holt | seasonal
PERIOD_S = float(os.getenv("PERIOD_S", "80"))            # wave period (seasonal only)


def log(**kw):
    print(json.dumps({"ts": time.time(), **kw}), flush=True)


def queue_stats():
    r = requests.get(f"{MGMT}/api/queues/%2F/{QUEUE}", auth=(USER, PASSWORD), timeout=5)
    r.raise_for_status()
    d = r.json()
    return d.get("messages", 0), d.get("message_stats", {}).get("publish", 0)


def main():
    config.load_incluster_config()
    apps = client.AppsV1Api()
    holt = HoltForecaster()
    seasonal = SeasonalNaiveForecaster(int(PERIOD_S / POLL_S))
    stabilizer = ScaleDownStabilizer(int(DOWN_WINDOW_S / POLL_S))
    last_pub, last_t, current = None, None, None
    while True:
        try:
            backlog, published = queue_stats()
            now = time.time()
            if last_pub is not None:
                rate = max(0.0, (published - last_pub) / (now - last_t))
                holt.update(rate)
                seasonal.update(rate)
                steps = HORIZON_S / POLL_S
                f = holt.forecast(steps)
                if FORECAST == "seasonal" and seasonal.ready():
                    f = seasonal.forecast(steps)
                f = max(f, rate)  # never forecast less than what is arriving right now
                want = replicas_needed(f, backlog, SERVICE_TIME_S, TARGET_UTIL, DRAIN_WINDOW_S, MIN_R, MAX_R)
                final = stabilizer.apply(want)
                if final != current:
                    apps.patch_namespaced_deployment_scale(TARGET, NAMESPACE, {"spec": {"replicas": final}})
                log(event="decision", rate=round(rate, 3), forecast=round(f, 3), backlog=backlog,
                    wanted=want, replicas=final, previous=current)
                current = final
            last_pub, last_t = published, now
        except Exception as exc:
            log(event="error", error=str(exc))
        time.sleep(POLL_S)


if __name__ == "__main__":
    main()
