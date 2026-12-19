"""Computes the metrics of ONE run, and aggregates runs into the final table and graphs.

  python experiments/analyze.py run  --dir experiments/results/cpu/run1 --target 5
  python experiments/analyze.py aggregate --root experiments/results

MinIO credentials are read from the environment (MINIO_ENDPOINT, MINIO_ROOT_USER, MINIO_ROOT_PASSWORD);
run_experiment.sh sets them from the Kubernetes Secret (nothing is stored on disk).
"""
import argparse
import glob
import json
import os

import pandas as pd


def minio_client():
    from minio import Minio
    return Minio(os.getenv("MINIO_ENDPOINT", "localhost:9000"), access_key=os.environ["MINIO_ROOT_USER"],
                 secret_key=os.environ["MINIO_ROOT_PASSWORD"], secure=False)


def read_json(cli, bucket, key):
    r = cli.get_object(bucket, key)
    try:
        return json.loads(r.read())
    finally:
        r.close(); r.release_conn()


def analyze_run(d, target, bucket="images"):
    sent = pd.read_csv(os.path.join(d, "sent.csv"))
    metrics = pd.read_csv(os.path.join(d, "metrics.csv"))
    accepted = sent[sent.http_status.astype(str) == "202"]
    cli = minio_client()
    rows = []
    for image_id in accepted.image_id:
        events = list(cli.list_objects(bucket, prefix=f"events/{image_id}/"))
        try:
            res = read_json(cli, bucket, f"results/{image_id}.json")
        except Exception:
            res = None
        rows.append({"image_id": image_id, "processed_count": len(events),
                     "latency_s": res.get("latency_s") if res and "error" not in res else None})
    per = pd.DataFrame(rows)
    per["done"] = per.latency_s.notna()
    per["violation"] = (~per.done) | (per.latency_s > target)  # a lost image counts as a violation
    per.to_csv(os.path.join(d, "per_image.csv"), index=False)

    m = metrics[metrics.replicas >= 0].copy()
    dt = m.ts.diff().fillna(0)
    worker_minutes = float((m.replicas * dt).sum() / 60.0)
    lat = per.latency_s.dropna()
    summary = {
        "images_sent": int(len(sent)), "images_accepted": int(len(accepted)),
        "completed": int(per.done.sum()), "lost": int((~per.done).sum()),
        "duplicates": int((per.processed_count > 1).sum()),   # processed more than once
        "latency_violations": int(per.violation.sum()),
        "violation_pct": round(100 * per.violation.mean(), 2),
        "avg_latency_s": round(float(lat.mean()), 3) if len(lat) else None,
        "p95_latency_s": round(float(lat.quantile(0.95)), 3) if len(lat) else None,
        "max_replicas": int(m.replicas.max()),
        "worker_minutes": round(worker_minutes, 2), "latency_target_s": target,
    }
    json.dump(summary, open(os.path.join(d, "summary.json"), "w"), indent=2)
    print(json.dumps(summary, indent=2))


def aggregate(root):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    rows = []
    for f in glob.glob(os.path.join(root, "*", "run*", "summary.json")):
        s = json.load(open(f))
        s["strategy"] = f.split(os.sep)[-3]; s["run"] = f.split(os.sep)[-2]
        rows.append(s)
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(root, "all_runs.csv"), index=False)
    agg = df.groupby("strategy").agg(
        runs=("run", "count"), violations_mean=("latency_violations", "mean"), violations_std=("latency_violations", "std"),
        violation_pct=("violation_pct", "mean"), p95_mean=("p95_latency_s", "mean"), avg_mean=("avg_latency_s", "mean"),
        worker_minutes_mean=("worker_minutes", "mean"), worker_minutes_std=("worker_minutes", "std"),
        lost_total=("lost", "sum"), duplicates_total=("duplicates", "sum")).round(2)
    agg.to_csv(os.path.join(root, "summary_by_strategy.csv"))
    print(agg.to_string())
    for col, err, ylabel, name in [("violations_mean", "violations_std", "Latency violations (images per run)", "violations"),
                                   ("worker_minutes_mean", "worker_minutes_std", "Cost (worker-minutes per run)", "worker_minutes")]:
        ax = agg[col].plot.bar(yerr=agg[err].fillna(0), capsize=4, figsize=(5, 3.2), color="#3b6ea5")
        ax.set_xlabel("Autoscaling strategy"); ax.set_ylabel(ylabel); plt.xticks(rotation=0); plt.tight_layout()
        plt.savefig(os.path.join(root, f"{name}.png"), dpi=200); plt.close()
    # replicas and queue over time, one run per strategy (run1)
    fig, axes = plt.subplots(2, 1, figsize=(6, 4.5), sharex=True)
    for f in sorted(glob.glob(os.path.join(root, "*", "run1", "metrics.csv"))):
        m = pd.read_csv(f); m = m[m.replicas >= 0]; t = (m.ts - m.ts.iloc[0]) / 60
        label = f.split(os.sep)[-3]
        axes[0].plot(t, m.replicas, label=label); axes[1].plot(t, m.queue_messages.clip(lower=0), label=label)
    axes[0].set_ylabel("Worker replicas"); axes[1].set_ylabel("Queue length (images)"); axes[1].set_xlabel("Time (minutes)")
    axes[0].legend(); plt.tight_layout(); plt.savefig(os.path.join(root, "timeline.png"), dpi=200)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run"); r.add_argument("--dir", required=True); r.add_argument("--target", type=float, default=5)
    g = sub.add_parser("aggregate"); g.add_argument("--root", default="experiments/results")
    a = ap.parse_args()
    analyze_run(a.dir, a.target) if a.cmd == "run" else aggregate(a.root)
