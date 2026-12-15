#!/usr/bin/env bash
# Exactly ONE component may control the worker replicas. This script removes the other ones.
# Usage: scripts/switch-strategy.sh fixed [N] | cpu | keda | predictive
set -euo pipefail
cd "$(dirname "$0")/.."
NS=inference
# remove everything that could scale the workers
kubectl -n $NS delete -f k8s/hpa-cpu.yaml --ignore-not-found >/dev/null
kubectl -n $NS delete scaledobject worker-keda-queue --ignore-not-found >/dev/null 2>&1 || true
kubectl -n $NS delete deploy predictive-scaler --ignore-not-found >/dev/null
case "${1:-}" in
  fixed)      kubectl -n $NS scale deploy/worker --replicas="${2:-4}" ;;
  cpu)        kubectl -n $NS scale deploy/worker --replicas=2; kubectl apply -f k8s/hpa-cpu.yaml ;;
  keda)       kubectl -n $NS scale deploy/worker --replicas=2; kubectl apply -f k8s/keda-queue.yaml ;;
  predictive) kubectl -n $NS scale deploy/worker --replicas=2; kubectl apply -f k8s/predictive-scaler.yaml ;;
  *) echo "usage: $0 fixed [N] | cpu | keda | predictive"; exit 1 ;;
esac
echo "strategy = $1"
