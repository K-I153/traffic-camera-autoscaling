 1. Introduction

1.1 Background and Context

Cloud computing has become a fundamental infrastructure for deploying modern applications, particularly those involving artificial intelligence (AI) and machine learning (ML). These applications often operate under dynamic workloads, where the number of incoming requests or processing tasks can vary significantly over time. Managing computing resources under such conditions is challenging: allocating insufficient resources may lead to increased processing delays and degraded service quality, whereas allocating excessive resources results in unnecessary resource consumption and higher operational costs.

Autoscaling provides a mechanism to address this challenge by dynamically adjusting the resources allocated to an application according to its workload. Traditional reactive autoscaling mechanisms rely on current system metrics, such as CPU and memory utilization, to trigger scaling operations. However, these mechanisms may react only after workload changes have occurred. Predictive autoscaling approaches attempt to anticipate future demand using historical workload observations, allowing resources to be provisioned before demand increases.

These challenges are particularly important for AI inference services. Deep learning models can require significant computational resources, and their performance depends on the ability of the serving infrastructure to handle variations in incoming requests. Consequently, efficient autoscaling must balance processing performance, response-time requirements, and resource utilization.

 1.2 Problem Statement and Motivation

This project focuses on an image-based traffic monitoring scenario in which images captured by traffic cameras are submitted to an AI inference service for vehicle detection. The workload may fluctuate over time, creating periods during which incoming images accumulate faster than available workers can process them.

In an asynchronous processing architecture, incoming tasks are placed in a message queue and consumed by worker instances. Therefore, CPU utilization alone may not provide sufficient information about the actual processing demand. Monitoring the number of pending tasks can provide an additional indicator of workload and help determine when more workers are required.

Existing research has explored different solutions to these challenges. Nagiyev et al. (2025) introduced Python-to-Kubernetes (PTK), a hybrid autoscaling framework that uses queue-length-driven horizontal scaling together with vertical resource scaling for task-based pipelines. Their evaluation includes a streaming machine learning inference pipeline, demonstrating the relevance of queue-based resource management for this type of workload.

Similarly, Razavi et al. (2022) proposed FA2, an autoscaling approach specifically designed for deep learning inference services. Their work considers processing time and queuing delay when making resource allocation decisions, with the objective of maintaining Service Level Agreement (SLA) requirements while reducing resource consumption.

Gujarati et al. (2017) introduced Swayam, a distributed autoscaling framework for machine learning inference services. It uses workload characteristics, prediction, and distributed resource provisioning to improve resource efficiency while satisfying response-time requirements.

Despite these contributions, comparing reactive, queue-driven, and predictive strategies within the same asynchronous image-inference workload remains an interesting experimental problem. This motivates the development and evaluation of different autoscaling strategies in a traffic-camera vehicle-detection scenario.

 1.3 Research Objectives

The main objective of this project is to design and evaluate different autoscaling strategies for an AI inference service processing traffic-camera images.

The specific objectives are:

- Implement an asynchronous image-processing pipeline using containerized services.
- Investigate CPU-based reactive autoscaling as a baseline strategy.
- Evaluate queue-driven autoscaling using the number of pending tasks as a scaling indicator.
- Investigate predictive autoscaling to anticipate workload variations.
- Compare the strategies in terms of processing performance, resource consumption, and reliability.

 1.4 Proposed System and Approach

The proposed system follows an asynchronous architecture composed of four main components:

1. **Upload API (FastAPI):** Receives image submissions from clients or traffic cameras.
2. **Object Storage (MinIO):** Stores uploaded images and the corresponding inference results.
3. **Message Queue (RabbitMQ):** Receives task messages and makes them available to processing workers.
4. **Inference Workers (YOLOv8n):** Consume queued tasks, retrieve the corresponding images from MinIO, perform vehicle detection, and store the results.

This architecture separates image submission from image processing, allowing multiple workers to process tasks independently.

Three autoscaling strategies are investigated:

- **CPU-based reactive autoscaling:** Adjusts the number of workers according to CPU utilization.
- **Queue-driven autoscaling:** Adjusts the number of workers according to the number of pending tasks in RabbitMQ.
- **Predictive autoscaling:** Uses historical workload observations to estimate future demand and anticipate the required number of workers.

The three strategies will be evaluated under different workload conditions to understand their respective advantages and limitations.

 1.5 Evaluation Metrics and Expected Contributions

The experimental evaluation focuses on three main metrics:

- **Latency target violations:** Measures the number or proportion of images that are not processed within the defined latency target.
- **Worker-minutes:** Measures the total worker usage during an experiment and provides an indication of resource consumption.
- **Processing reliability:** Evaluates whether submitted images are processed exactly once, without being lost or processed more than once.

The main contribution of this project is an experimental comparison of reactive, queue-driven, and predictive autoscaling strategies within an asynchronous AI inference pipeline. By analyzing both processing performance and resource consumption, the project aims to identify how different scaling decisions influence the efficiency and reliability of traffic-camera image processing.

 1.6 Report Organization

The remainder of this report is organized as follows. Section 2 presents the related work and discusses existing research on autoscaling for task-based pipelines and machine learning inference services. Section 3 describes the proposed system architecture and implementation. Section 4 presents the experimental methodology and evaluation metrics. Section 5 discusses the experimental results and compares the investigated autoscaling strategies. Finally, Section 6 concludes the report and presents possible future improvements.

 References

[1] A. Nagiyev, E. Bajrovic, and S. Benkner, "Hybrid Reactive Autoscaling for Task-Based Pipelines on Kubernetes," IEEE International Conference on Cloud Computing Technology and Science (CloudCom), 2025. DOI: 10.1109/CloudCom67567.2025.11331409.

[2] K. Razavi, M. Luthra, B. Koldehofe, M. Mühlhäuser, and L. Wang, "FA2: Fast, Accurate Autoscaling for Serving Deep Learning Inference with SLA Guarantees," IEEE Real-Time and Embedded Technology and Applications Symposium (RTAS), 2022, pp. 146–159. DOI: 10.1109/RTAS54340.2022.00020.

[3] A. Gujarati, S. Elnikety, Y. He, K. S. McKinley, and B. B. Brandenburg, "Swayam: Distributed Autoscaling to Meet SLAs of Machine Learning Inference Services with Resource Efficiency," Proceedings of the 18th ACM/IFIP/USENIX Middleware Conference, 2017. DOI: 10.1145/3135974.3135993.
