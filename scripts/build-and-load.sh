#!/usr/bin/env bash
# Builds the three images and loads them into the kind cluster (no registry needed).
# Usage: scripts/build-and-load.sh [lite]    lite = worker without YOLO (simulate mode, fast build)
set -euo pipefail
CLUSTER=autoscaling-cluster
YOLO=1; [ "${1:-}" = "lite" ] && YOLO=0
docker build -t traffic-api:local app/api
docker build -t traffic-scaler:local app/scaler
docker build --build-arg INSTALL_YOLO=$YOLO -t traffic-worker:local app/worker
kind load docker-image traffic-api:local traffic-scaler:local traffic-worker:local --name "$CLUSTER"
