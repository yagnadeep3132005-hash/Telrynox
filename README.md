# Telrynox
### AI-Powered Infrastructure Intelligence Platform

Telrynox is an extensible infrastructure intelligence platform designed to detect unusual infrastructure behaviour, analyse system telemetry, and support intelligent incident investigation.

The long-term vision is to help users monitor websites, servers, cloud environments, containers, applications, and other infrastructure through a unified platform.

**Current development stage:** ML anomaly detection engine, API and database integration.

---

## Project Vision

Telrynox aims to simplify infrastructure monitoring by combining:

- Machine learning-based anomaly detection.
- Unified infrastructure telemetry collection.
- Automated alert management.
- GenAI-powered incident investigation.
- Infrastructure health and performance dashboards.

The goal is to minimise the technical effort required from users when connecting and monitoring their infrastructure.

## Current Implementation

### 1. Machine Learning Anomaly Detection

The initial anomaly detection engine was developed using the ServerMachineDataset.

Models implemented and evaluated:

- Isolation Forest
- Local Outlier Factor (LOF)
- One-Class SVM

**Selected champion model:** Isolation Forest.

Champion configuration:

- Estimators: 300
- Maximum samples: 0.8

Holdout evaluation:

| Metric | Result |
|---|---:|
| Precision | 29.47% |
| Recall | 93.62% |
| F1-score | 44.83% |
| F2-score | 65.22% |
| Accuracy | 78.20% |

The model prioritises anomaly detection recall, with a corresponding false-positive trade-off.

### 2. Experiment Tracking

MLflow is used for:

- Model experiment tracking.
- Parameter logging.
- Metric logging.
- Model artifact management.
- Model comparison and selection.

### 3. Backend API

FastAPI provides the prediction and alert management interface.

Implemented endpoints:

| Method | Endpoint | Description |
|---|---|---|
| GET | `/` | Welcome endpoint |
| GET | `/health` | API health check |
| POST | `/predict` | Single-observation prediction |
| POST | `/predict/batch` | Batch prediction |
| GET | `/alerts` | Retrieve historical predictions |
| GET | `/alerts?anomaly_only=true` | Retrieve anomaly records |
| GET | `/alerts/stats` | Prediction statistics |

The prediction endpoints save their results to PostgreSQL.

### 4. Database

PostgreSQL stores prediction history, including:

- Prediction result.
- Anomaly classification.
- Anomaly score.
- Detection threshold.
- Message.
- Timestamp.

### 5. Containerisation

Docker and Docker Compose are used to package and run the API and PostgreSQL services.

---

## Technology Stack

| Technology | Purpose |
|---|---|
| Python | Core development and ML |
| Scikit-learn | Machine learning |
| Pandas and NumPy | Data processing |
| MLflow | Experiment tracking |
| FastAPI | Backend API |
| PostgreSQL | Persistent storage |
| SQLAlchemy | Database integration |
| Docker | Containerisation |
| Docker Compose | Multi-service orchestration |
| Git and GitHub | Version control |

---

## Repository Structure

```text
Telrynox/
├── data/
│   └── processed/
├── models/
├── notebooks/
│   ├── 01_environment_check.ipynb
│   ├── 02_eda.ipynb
│   ├── 03_model_training.ipynb
│   └── 04_mlflow_tracking.ipynb
├── src/
│   ├── api/
│   ├── database/
│   └── evaluation/
├── Dockerfile
├── compose.yaml
├── requirements.txt
├── .gitignore
└── README.md
```

## Running Locally

### Prerequisites

- Python 3.11
- Docker Desktop
- Git
- Git LFS

### Setup

Clone the repository:

```bash
git clone <YOUR_GITHUB_REPOSITORY_URL>
cd Telrynox
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Create a local `.env` file containing the required PostgreSQL configuration. Never commit this file.

Build and start services:
