#!/usr/bin/env bash
# One experiment run.  Usage: experiments/run_experiment.sh <strategy> <run-number> [fixed-replicas]
#   strategy = fixed | cpu | keda | predictive
# Optional chaos test (exactly-once): CHAOS_AT=40 CHAOS_KILL=2 experiments/run_experiment.sh keda 1
set -euo pipefail
cd "$(dirname "$0")/.."
STRATEGY=${1:?strategy}; RUN=${2:?run number}; FIXED=${3:-4}
NS=inference; TARGET=${LATENCY_TARGET_S:-5}
OUT=experiments/results/$STRATEGY/run$RUN; mkdir -p "$OUT"

scripts/switch-strategy.sh "$STRATEGY" $([ "$STRATEGY" = fixed ] && echo "$FIXED")
echo "waiting for the initial replicas and an empty queue..."
kubectl -n $NS rollout status deploy/worker --timeout=300s
kubectl -n $NS exec rabbitmq-0 -- rabbitmqctl -q purge_queue image_tasks >/dev/null || true
sleep 90   # let the previous run's extra workers scale down

# credentials from the cluster Secret (never written to a file)
export MINIO_ROOT_USER=$(kubectl -n $NS get secret minio-secret -o jsonpath='{.data.MINIO_ROOT_USER}' | base64 -d)
export MINIO_ROOT_PASSWORD=$(kubectl -n $NS get secret minio-secret -o jsonpath='{.data.MINIO_ROOT_PASSWORD}' | base64 -d)
export MINIO_ENDPOINT=localhost:9000

kubectl -n $NS port-forward svc/api 8000:8000 >/dev/null 2>&1 & PF_API=$!
kubectl -n $NS port-forward svc/minio 9000:9000 >/dev/null 2>&1 & PF_MINIO=$!
python3 experiments/collect_metrics.py --out "$OUT/metrics.csv" & COLLECTOR=$!
trap 'kill $PF_API $PF_MINIO $COLLECTOR 2>/dev/null || true' EXIT
sleep 5

if [ -n "${CHAOS_AT:-}" ]; then   # kill worker pods in the middle of the run
  ( sleep "$CHAOS_AT"; for p in $(kubectl -n $NS get pods -l app=worker -o name | shuf | head -n "${CHAOS_KILL:-2}"); do
      kubectl -n $NS delete "$p" --grace-period=0 --force; done ) &
fi

python3 experiments/load_generator.py --url http://localhost:8000 --tag "$STRATEGY-r$RUN" --out "$OUT/sent.csv" ${LOAD_ARGS:-}

echo "waiting for the queue to drain (max 5 min)..."
for _ in $(seq 60); do
  Q=$(kubectl -n $NS exec rabbitmq-0 -- rabbitmqctl -q list_queues name messages_unacknowledged messages 2>/dev/null | awk '$1=="image_tasks"{print $3}')
  [ "${Q:-1}" = "0" ] && break; sleep 5
done
sleep 10
kill $COLLECTOR 2>/dev/null || true; wait $COLLECTOR 2>/dev/null || true
python3 experiments/analyze.py run --dir "$OUT" --target "$TARGET"
