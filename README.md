# P09: Reactive, Queue-Driven and Predictive Autoscaling for AI Inference

## Team
*   Kawthar: Infrastructure & CI/CD
*   Touunarouz: Application & Data
*   Hasna: Experimentation & Report

## Architecture

```mermaid
 flowchart LR
    A[Client / Traffic Camera] -->|POST /upload| B[Upload API<br/>FastAPI]
    B -->|1. Stocke image| C[MinIO<br/>Object Storage]
    B -->|2. Publie message| D[RabbitMQ<br/>task_queue]
    D -->|3. Consomme| E[Worker<br/>YOLOv8n Inference]
    E -->|4. Lit image| C
    E -->|5. Stocke résultat| C 
```
## Prerequisites
*   Docker
*   kind (Kubernetes in Docker)
*   kubectl

## How to Run Locally
## Running MinIO locally

To start the MinIO object storage service on your local Kubernetes cluster:

```bash
kubectl apply -f k8s/namespace.yaml
kubectl apply -f k8s/minio.yaml
kubectl port-forward -n inference svc/minio 9001:9001 ```
Once the port-forward is running, open your web browser and go to:
http://localhost:9001

Credentials:

Username: minioadmin

Password: minioadmin
## Directory Structure
*   `/k8s` - Kubernetes manifests
*   `/app` - Application source code (API, Worker)
*   `/experiments` - Load generation and metric collection scripts
*   `/report` - LaTeX source
