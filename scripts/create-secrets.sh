#!/usr/bin/env bash
# Creates the Secrets with RANDOM passwords. Nothing secret is stored in the repository.
# Idempotent: an existing Secret is kept (otherwise the broker/storage passwords would change).
set -euo pipefail
NS=inference
kubectl get namespace "$NS" >/dev/null 2>&1 || kubectl apply -f k8s/namespace.yaml

if ! kubectl -n "$NS" get secret minio-secret >/dev/null 2>&1; then
  kubectl -n "$NS" create secret generic minio-secret \
    --from-literal=MINIO_ROOT_USER=minio \
    --from-literal=MINIO_ROOT_PASSWORD="$(openssl rand -hex 12)"
fi
if ! kubectl -n "$NS" get secret rabbitmq-secret >/dev/null 2>&1; then
  kubectl -n "$NS" create secret generic rabbitmq-secret \
    --from-literal=RABBITMQ_DEFAULT_USER=rabbit \
    --from-literal=RABBITMQ_DEFAULT_PASS="$(openssl rand -hex 12)"
fi
# Connection string for KEDA, built from the secret above
USER_=$(kubectl -n "$NS" get secret rabbitmq-secret -o jsonpath='{.data.RABBITMQ_DEFAULT_USER}' | base64 -d)
PASS_=$(kubectl -n "$NS" get secret rabbitmq-secret -o jsonpath='{.data.RABBITMQ_DEFAULT_PASS}' | base64 -d)
kubectl -n "$NS" create secret generic rabbitmq-keda \
  --from-literal=host="amqp://${USER_}:${PASS_}@rabbitmq.inference.svc.cluster.local:5672/" \
  --dry-run=client -o yaml | kubectl apply -f -
echo "secrets ready"
