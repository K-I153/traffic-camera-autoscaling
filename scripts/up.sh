#!/usr/bin/env bash
# Deploys the whole stack from a fresh clone onto the kind cluster `autoscaling-cluster`.
# Usage: scripts/up.sh [lite]
set -euo pipefail
cd "$(dirname "$0")/.."
kind get clusters | grep -qx autoscaling-cluster || kind create cluster --name autoscaling-cluster
kubectl config use-context kind-autoscaling-cluster

scripts/create-secrets.sh
scripts/build-and-load.sh "${1:-}"

kubectl apply -f k8s/minio.yaml -f k8s/rabbitmq.yaml
kubectl -n inference rollout status deploy/minio --timeout=900s
kubectl -n inference rollout status statefulset/rabbitmq --timeout=1200s
kubectl apply -f k8s/api.yaml -f k8s/worker.yaml
[ "${1:-}" = "lite" ] && kubectl -n inference set env deploy/worker INFERENCE_MODE=simulate
kubectl -n inference rollout status deploy/api --timeout=600s
kubectl -n inference rollout status deploy/worker --timeout=600s
kubectl -n inference get pods
