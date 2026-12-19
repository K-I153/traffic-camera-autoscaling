# P09 — Reactive, Queue-Driven and Predictive Autoscaling for AI Inference

[![CI](https://github.com/K-I153/traffic-camera-autoscaling/actions/workflows/ci.yml/badge.svg)](https://github.com/K-I153/traffic-camera-autoscaling/actions/workflows/ci.yml)

Master ISDIN · Cloud-Native Architectures · Ibn Zohr University — Group G05

| Member | Role |
|---|---|
| Kawthar Ikrichi | Infrastructure & CI/CD  |
| Tounarouz Akdim | Application & Data  |
| Hasna Boumegrd | Experimentation & Report |

## Architecture

```mermaid
flowchart LR
    A[Load generator / traffic camera] -->|POST /upload| B[Upload API - FastAPI]
    B -->|1. image| C[(MinIO)]
    B -->|2. task| D[[RabbitMQ: image_tasks]]
    D -->|3. consume| E[Workers - YOLOv8n]
    E -->|4. read image| C
    E -->|5. result + event| C
    F[Autoscaler: fixed / CPU HPA / KEDA queue / predictive] -.->|replicas| E
    F -.->|reads queue length / arrival rate| D
```

* **Exactly-once effect.** RabbitMQ delivers *at least once*. A worker acks a message only after the result
  `results/<id>.json` is stored; before working it checks whether that result already exists and, if so, only acks.
  Each real processing writes `events/<id>/...`, so the experiments can count duplicates and losses.
* **Strategies** (`scripts/switch-strategy.sh`): `fixed N` (baseline), `cpu` (HPA), `keda` (queue length), `predictive`
  (Holt forecast of the arrival rate, `app/scaler`). Exactly one controls the workers at a time.

## Prerequisites

Docker, [kind](https://kind.sigs.k8s.io/), kubectl, helm, Python 3.10+, `openssl`. About 4 GB RAM for Docker is enough in lite mode (`scripts/up.sh lite`); the YOLO image needs more (WSL: `.wslconfig`).

## Deploy from a fresh clone

```bash
git clone https://github.com/K-I153/traffic-camera-autoscaling.git && cd traffic-camera-autoscaling
scripts/up.sh            # cluster + secrets + images + MinIO + RabbitMQ + API + workers (YOLO image: ~10 min first time)
# scripts/up.sh lite     # same, but workers in "simulate" mode (no model download, fast)
scripts/install-addons.sh  # metrics-server (CPU HPA) and KEDA
kubectl -n inference get pods     # everything 1/1 Running
```

Passwords are **generated randomly** by `scripts/create-secrets.sh` and live only in the cluster; none is stored in this repository.

On a slow connection the first deployment can take 25 to 30 minutes (the images are large). If a step times out, run it again: `up.sh` and `install-addons.sh` can be repeated. If the KEDA pods stay in `ErrImagePull`, pull the images on the host (`docker pull ghcr.io/kedacore/keda:2.21.2`, and the same for `keda-metrics-apiserver` and `keda-admission-webhooks`), import each one into the node with `docker save <image> | docker exec -i autoscaling-cluster-control-plane ctr -n k8s.io images import --digests -`, then run `scripts/install-addons.sh` again.

Quick test:
```bash
kubectl -n inference port-forward svc/api 8000:8000 &
curl -F "file=@some.jpg" -F "image_id=test1" http://localhost:8000/upload     # -> 202
kubectl -n inference logs -l app=worker --tail=5                              # "processed" event
kubectl -n inference port-forward svc/minio 9001:9001                         # console: bucket images/results/test1.json
```
Console login: user `minio`, password from `kubectl -n inference get secret minio-secret -o jsonpath='{.data.MINIO_ROOT_PASSWORD}' | base64 -d`.

## Reproduce the experiments

```bash
python3 -m venv .venv && source .venv/bin/activate && pip install -r experiments/requirements.txt
for s in fixed cpu keda predictive; do for r in 1 2 3; do experiments/run_experiment.sh $s $r; done; done
python experiments/analyze.py aggregate --root experiments/results      # table + graphs
# Experiments use the lite workers (`scripts/up.sh lite`, INFERENCE_MODE=simulate: 400 ms CPU loop instead of YOLO).
# Never repeat a run under the same number (image ids contain it, so the old results would be reused): use a new number.
# exactly-once test (kill 2 workers 100 s into the run, during the first wave):
CHAOS_AT=100 CHAOS_KILL=2 experiments/run_experiment.sh keda 9
```
Every run replays the **same** traffic (fixed seed, `experiments/load_generator.py`: 3 waves of 20 s at 6 images/s, 60 s quiet
phases at 0.3 images/s). Latency target: 5 s from upload to stored result. Raw data per run is in `experiments/results/<strategy>/run<k>/`
(`sent.csv`, `metrics.csv`, `per_image.csv`, `summary.json`).

Metrics: *latency violations* = images later than the target **or lost**; *worker-minutes* = integral of the number of worker pods over the run.

## Repository layout

```
app/api  app/worker  app/scaler   services (Dockerfile each)
k8s/                              manifests (namespace, minio, rabbitmq, api, worker, hpa-cpu, keda-queue, predictive-scaler)
scripts/                          up.sh, create-secrets.sh, build-and-load.sh, install-addons.sh, switch-strategy.sh
experiments/                      load generator, metrics collector, analysis, run_experiment.sh, results/
tests/                            unit tests (run in CI)   .github/workflows/ci.yml   CI: tests + image builds
```

## External code 

FastAPI, pika, MinIO SDK, Ultralytics YOLOv8 (AGPL-3.0, pre-trained `yolov8n.pt`), KEDA, metrics-server, RabbitMQ.
 
