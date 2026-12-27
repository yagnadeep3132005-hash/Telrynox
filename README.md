
# Telrynox
### AI-Powered Infrastructure Intelligence Platform

Telrynox is a multi-tenant infrastructure intelligence platform designed to collect infrastructure telemetry, detect unusual system behaviour, and support intelligent incident investigation.

Its long-term vision is to provide a unified monitoring experience across servers, websites, containers, Kubernetes clusters, and cloud infrastructure.

**Current development stage:** Foundation and common telemetry schema.

---

## Project Vision

Telrynox aims to simplify infrastructure monitoring through:

- Unified infrastructure telemetry collection.
- Machine learning-based anomaly detection.
- Automated alert management.
- GenAI-powered incident investigation.
- Infrastructure health and performance dashboards.
- Secure multi-tenant customer environments.

The platform is designed around a common telemetry pipeline so different infrastructure sources can eventually be monitored through a consistent interface.

---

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
- Parameter and metric logging.
- Model artifact management.
- Model comparison and selection.

### 3. Unified Telemetry Schema

Telrynox defines a common telemetry structure for different infrastructure sources.

Supported source categories:

- Server
- Website
- Container
- Cloud

Telemetry records include:

- Timestamp
- Source type
- Entity identifier
- Metric name
- Metric value
- Unit
- Optional hostname
- Additional tags

Telemetry batches support UUID-based identification and contain between 1 and 1,000 records.

See [Unified Telemetry Schema](docs/telemetry-schema.md).

### 4. Windows Server Collector

The current Windows collector collects:

- CPU utilization.
- Memory utilization.
- Disk utilization.
- Network bytes sent and received.
- Network upload and download throughput.

Collector reliability features include:

- Persistent pending batch storage.
- Retry scheduling.
- Exponential backoff.
- Retry-After handling.
- Dead-letter storage.
- Batch acknowledgement validation.

### 5. Backend API

FastAPI provides authentication, anomaly prediction, alert management, and telemetry ingestion.

Implemented endpoints:

| Method | Endpoint | Authentication | Description |
|---|---|---|---|
| GET | `/` | Public | Welcome endpoint |
| GET | `/health` | Public | Health check |
| POST | `/auth/login` | Public | Customer login |
| GET | `/auth/me` | JWT | Current user profile |
| POST | `/predict` | JWT | Single anomaly prediction |
| POST | `/predict/batch` | JWT | Batch anomaly prediction |
| GET | `/alerts` | JWT | Retrieve customer alerts |
| GET | `/alerts/stats` | JWT | Customer alert statistics |
| POST | `/telemetry` | Collector API key | Single telemetry ingestion |
| POST | `/telemetry/batch` | Collector API key | Batch telemetry ingestion |
| GET | `/telemetry` | JWT | Retrieve customer telemetry |

Interactive API documentation is available through FastAPI's `/docs` endpoint when the API is running.

### 6. Authentication and Multi-Tenancy

Telrynox implements customer-based data isolation.

Current capabilities:

- Customer-specific user accounts.
- Password hashing using Argon2.
- JWT-based customer authentication.
- Collector API-key authentication.
- Customer-scoped telemetry retrieval.
- Customer-scoped anomaly alert retrieval.
- Collector-to-customer ownership enforcement at database level.

Customer ownership is determined by authenticated identities rather than trusted customer identifiers supplied by telemetry clients.

### 7. Database and Migrations

PostgreSQL stores:

- Customer records.
- User accounts.
- Collector registrations.
- Telemetry metrics.
- Telemetry batch registry.
- Anomaly alerts.

SQLAlchemy is used for database integration, and Alembic manages database schema migrations.

Telemetry batch ingestion includes idempotency protection to prevent duplicate storage when an already processed batch is retried.

### 8. Containerisation

Docker and Docker Compose are used to package and run the API and PostgreSQL services.

---

## Technology Stack

| Technology | Purpose |
|---|---|
| Python | Core development |
| Scikit-learn | Machine learning |
| Pandas and NumPy | Data processing |
| MLflow | Experiment tracking |
| FastAPI | Backend API |
| Pydantic | Data validation |
| PostgreSQL | Persistent storage |
| SQLAlchemy | Database integration |
| Alembic | Database migrations |
| Argon2 | Password hashing |
| JWT | User authentication |
| Docker | Containerisation |
| Docker Compose | Service orchestration |
| Git and GitHub | Version control |
| Git LFS | Model artifact storage |
| Pytest | Automated testing |

---

## Repository Structure

```text
Telrynox/
├── data/
│   └── processed/
├── docs/
│   ├── architecture.md
│   └── telemetry-schema.md
├── migrations/
│   ├── versions/
│   └── env.py
├── models/
├── notebooks/
├── scripts/
├── src/
│   ├── api/
│   ├── auth/
│   ├── database/
│   ├── evaluation/
│   └── telemetry/
├── tests/
├── .dockerignore
├── .env.example
├── .gitignore
├── .gitattributes
├── alembic.ini
├── Dockerfile
├── compose.yaml
├── requirements.txt
└── README.md
```

---

## Running Locally

### Prerequisites

- Python 3.11
- Docker Desktop
- Git
- Git LFS

### 1. Clone the Repository

```bash
git clone <YOUR_GITHUB_REPOSITORY_URL>
cd Telrynox
git lfs install
git lfs pull
```

### 2. Create the Environment

Create a local `.env` file using `.env.example` as a template.

Configure:

- PostgreSQL credentials.
- JWT signing secret.
- Registered collector API key.

Never commit `.env` or share its secret values.

### 3. Install Dependencies

Activate your Python environment and install dependencies:

```bash
pip install -r requirements.txt
```

### 4. Start PostgreSQL

Start the database service:

```bash
docker compose up -d database
```

Check its status:

```bash
docker compose ps
```

### 5. Run Database Migrations

Run Alembic migrations from the project root:

```bash
alembic upgrade head
```

When running Alembic directly from Windows, configure `POSTGRES_HOST=localhost` for that command because PostgreSQL is published on the host's port 5432. The API container uses the Docker service hostname `database`.

### 6. Start the API

For local development:

```bash
uvicorn src.api.main:app --reload --host 127.0.0.1 --port 8001
```

Check:

```text
http://127.0.0.1:8001/health
```

Interactive API documentation:

```text
http://127.0.0.1:8001/docs
```

### 7. Start the Windows Collector

In a separate terminal, activate the same Python environment and run:

```bash
python -m src.telemetry.server_collector
```

The current collector sends batches to:

```text
http://127.0.0.1:8001/telemetry/batch
```

It requires a registered collector ID and its corresponding API key.

---

## Running with Docker Compose

Build and start the services:

```bash
docker compose up --build -d
```

Check service status:

```bash
docker compose ps
```

API:

```text
http://localhost:8000
```

API documentation:

```text
http://localhost:8000/docs
```

Database:

```text
localhost:5432
```

Stop services:

```bash
docker compose down
```

The PostgreSQL data volume is retained when services are stopped. Do not use `docker compose down -v` unless you intentionally want to delete the database volume.

**Database migrations:** The Docker image includes Alembic and the migration files. The API container can inspect and execute migrations using the Docker database hostname `database`. The current database migration state has been verified at `e25e6d92fd67`.

---

## Testing

Run the complete test suite:

```bash
pytest -v
```

The test suite covers:

- API health and authentication.
- Customer data isolation.
- Telemetry schema validation.
- Collector authentication and ingestion.
- Batch idempotency.
- Telemetry storage and retry behaviour.
- Network metric collection.
- Feature engineering.

---

## Development Roadmap

1. **Foundation and common telemetry schema**
   Define how every infrastructure collector represents its data.
2. **Website monitoring**
   Build a URL-based monitoring system that requires minimal customer setup.
3. **Infrastructure collectors**
   Windows, Linux, Docker, Kubernetes and cloud integrations.
4. **Feature engineering and ML**
   Build compatible feature pipelines and train models using real telemetry.
5. **Intelligent alert management**
   Filtering, severity, correlation, incident history and statistics.
6. **GenAI intelligence layer**
   Natural-language incident investigation grounded in collected evidence.
7. **Customer-facing product**
   Onboarding, dashboard, authentication, deployment and documentation.

---

## Security

- Never commit `.env` files or credentials.
- Use strong JWT signing secrets.
- Keep collector API keys private.
- Use Git LFS for model artifacts.
- Enforce customer ownership through authenticated identities.
- Do not expose customer telemetry across tenant boundaries.

---

## Project Status

Telrynox is under active development.

The current focus is completing the foundation, common telemetry schema, secure ingestion pipeline, and multi-tenant data ownership before beginning website monitoring.
