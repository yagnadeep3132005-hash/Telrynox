# Telrynox — System Architecture

## 1. Overview

Telrynox is an AI-powered infrastructure intelligence platform designed to detect abnormal behaviour in infrastructure telemetry.

The current implementation contains a machine learning anomaly detection engine, a FastAPI service, PostgreSQL alert storage, MLflow experiment tracking, and Docker-based deployment.

The long-term objective is to support monitoring across websites, servers, applications, containers, Kubernetes clusters, and cloud infrastructure.

## 2. Current Architecture

```text
ServerMachineDataset
        |
        v
Data Processing and Feature Engineering
        |
        v
Machine Learning Models
(Isolation Forest, LOF, One-Class SVM)
        |
        v
FastAPI Prediction Service
        |
        v
Anomaly Detection and Scoring
        |
        v
PostgreSQL Alert Database
        |
        v
Alert Retrieval and Statistics API
```

## 3. Machine Learning Layer

The current ML engine was developed using the ServerMachineDataset.

Three anomaly detection algorithms were evaluated:

- Isolation Forest
- Local Outlier Factor (LOF)
- One-Class SVM

Isolation Forest was selected as the champion model.

Its selected parameters are:

- n_estimators: 300
- max_samples: 0.8

The model uses a decision threshold to classify observations as normal or anomalous.

### Champion Model — Holdout Evaluation

| Metric | Result |
|---|---:|
| Precision | 29.47% |
| Recall | 93.62% |
| F1 Score | 44.83% |
| F2 Score | 65.22% |
| Accuracy | 78.20% |

The model prioritises anomaly detection recall. Its relatively low precision indicates that false-positive alerts remain an important area for improvement.

## 4. API Layer

The backend is implemented using FastAPI.

Current endpoints:

| Method | Endpoint | Purpose |
|---|---|---|
| GET | / | API information |
| GET | /health | Health check |
| POST | /predict | Single prediction |
| POST | /predict/batch | Batch predictions |
| GET | /alerts | Retrieve alerts |
| GET | /alerts/stats | Alert statistics |

The prediction service loads the trained Isolation Forest model and processes incoming feature observations.

Predictions and anomaly information are stored in PostgreSQL.

## 5. Database Layer

PostgreSQL is used to persist anomaly alerts.

The current anomaly alert records contain:

- Alert ID
- Prediction
- Anomaly classification
- Anomaly score
- Decision threshold
- Message
- Creation timestamp

The database layer uses SQLAlchemy for database interaction.

## 6. Experiment Tracking

MLflow is used to track model experiments, parameters, metrics, and model artifacts.

The experiments include the three evaluated anomaly detection algorithms.

Local MLflow tracking data is maintained separately and is excluded from Git version control.

## 7. Containerisation

Docker is used to package the FastAPI application and its dependencies.

Docker Compose manages the current application services:

- Telrynox API
- PostgreSQL database

The database uses a persistent Docker volume.

Environment-specific configuration is supplied through environment variables.

## 8. Security and Configuration

- Actual environment credentials are stored in a local `.env` file.
- `.env` is excluded from Git.
- `.env.example` provides a safe configuration template.
- Raw datasets and local MLflow tracking data are excluded from Git.
- Trained model files are managed through Git LFS.

## 9. Future Architecture

The following capabilities are planned and are not yet implemented:

### Infrastructure Data Collection
- Website availability and performance monitoring.
- Windows and Linux server telemetry collection.
- Docker and Kubernetes monitoring.
- AWS, Azure, and Google Cloud integrations.
- Application, API, and database monitoring.

### Unified Telemetry Pipeline
- Source-specific data collectors.
- Unified telemetry schema.
- Feature engineering and validation.
- Automated telemetry ingestion.

### Intelligence Layer
- Specialised anomaly detection models.
- Model selection based on telemetry type.
- LLM-powered alert explanations.
- Incident summarisation.
- Evidence-grounded investigation suggestions.

### Product Layer
- Interactive monitoring dashboard.
- Customer authentication and multi-tenancy.
- Infrastructure onboarding and configuration.
- Alert management and notifications.

## 10. Architectural Direction

The intended long-term architecture is:

```text
Infrastructure Sources
        |
        v
Telemetry Collectors
        |
        v
Unified Telemetry Pipeline
        |
        v
Feature Engineering
        |
        v
ML Anomaly Detection Engine
        |
        v
Alert and Event Storage
        |
        v
LLM Intelligence Layer
        |
        v
Monitoring Dashboard
```

The existing anomaly detection engine will be preserved as the initial ML foundation while the platform expands to support additional infrastructure telemetry sources.