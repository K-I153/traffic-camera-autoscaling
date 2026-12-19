#!/usr/bin/env bash
# metrics-server (needed by the CPU HPA) and KEDA (needed by the queue-length strategy).
set -euo pipefail
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml
kubectl -n kube-system patch deployment metrics-server --type=json \
  -p '[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]'
helm repo add kedacore https://kedacore.github.io/charts
helm repo update
helm upgrade --install keda kedacore/keda --namespace keda --create-namespace --wait --timeout 20m
kubectl -n kube-system rollout status deploy/metrics-server --timeout=600s
