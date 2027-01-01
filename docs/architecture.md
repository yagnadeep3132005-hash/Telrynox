
# Telrynox - System Architecture

## 1. Overview

Telrynox is a multi-tenant AI-powered infrastructure intelligence platform designed to collect infrastructure telemetry, detect unusual behaviour, and support intelligent incident investigation.

The current implementation includes:

- Machine learning anomaly detection.
- A unified telemetry schema.
- Windows, Linux, Docker and Kubernetes telemetry collectors.
- AWS CloudWatch, Azure Monitor and Google Cloud Monitoring adapters.
- Shared collector delivery, persistent storage, retry and dead-letter handling.
- Website monitoring and authenticated telemetry ingestion.
- Customer authentication and multi-tenant data isolation.
- PostgreSQL storage.
- Telemetry feature engineering.
- MLflow experiment tracking.
- Docker-based application services.

The long-term objective is to support monitoring across websites, servers, applications, containers, Kubernetes clusters, and cloud infrastructure.

## 2. Current System Architecture

The current implementation contains two connected but distinct processing paths.

### 2.1 Telemetry Collection and Processing

```text
Infrastructure Sources
      |
      v
Platform Collectors
(Windows, Linux, Docker, Kubernetes, Cloud)
      |
      v
Persistent Batch Storage
      |
      v
Collector API-Key Authentication
      |
      v
Telemetry Batch API
      |
      v
Schema Validation
      |
      v
Customer Ownership Verification
      |
      v
PostgreSQL Telemetry Storage
      |
      v
Customer-Scoped Telemetry Retrieval
      |
      v
Telemetry Quality Checks
      |
      v
Feature Engineering
```

The collector gathers system measurements and submits telemetry batches to the API.

Pending batches are retained locally for retry when delivery fails.

The API authenticates the collector, validates incoming telemetry, associates records with the collector's registered customer, and stores them in PostgreSQL.

Retrieved telemetry can then be processed by the feature-engineering pipeline.

### 2.2 Machine Learning Prediction Path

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
FastAPI Prediction API
        |
        v
Anomaly Detection and Scoring
        |
        v
Customer-Scoped Alert Storage
        |
        v
Alert Retrieval and Statistics API
```

This is the existing anomaly prediction workflow.

The live telemetry ingestion and feature-engineering pipeline are implemented separately. Automatic production integration of live telemetry with the anomaly detection engine remains future work.

## 3. Unified Telemetry Schema

Telrynox uses a common telemetry structure to represent measurements from different infrastructure sources.

Supported source categories:

- Server
- Website
- Container
- Cloud

The telemetry record contains:

| Field | Description |
|---|---|
| timestamp | Time of measurement |
| source_type | Infrastructure source category |
| entity_id | Monitored resource identifier |
| metric_name | Measurement name |
| metric_value | Finite numerical value |
| unit | Measurement unit |
| hostname | Optional host identifier |
| tags | Additional metadata |

Telemetry is submitted through a batch structure containing:

- Unique batch UUID.
- Registered collector identifier.
- One or more telemetry records.

Batches support between 1 and 1,000 records.

Unknown fields, invalid source types, timezone-naive timestamps, and non-finite numerical measurements are rejected.

Customer ownership is derived from the authenticated collector rather than accepted from the telemetry payload.

Detailed schema documentation is available in [Unified Telemetry Schema](telemetry-schema.md).

## 4. Telemetry Collector Layer

### 4.1 Windows Server Collector

The current Windows collector uses Python and psutil to collect:

- CPU utilization.
- Memory utilization.
- Disk utilization.
- Network bytes sent and received.
- Network upload throughput.
- Network download throughput.

Network measurements are collected independently for each network interface.

### 4.2 Collector Reliability

The collector includes:

- Persistent local telemetry storage.
- Pending batch queues.
- Retry scheduling.
- Exponential backoff.
- HTTP Retry-After handling.
- Dead-letter storage.
- Batch acknowledgement validation.

Transient delivery failures are retried. Permanent HTTP errors are moved to dead-letter storage.

The current collector sends telemetry to the local development API at:

`http://127.0.0.1:8001/telemetry/batch`

### 4.2 Linux, Docker and Kubernetes Collectors

Telrynox includes Linux server, Docker container and Kubernetes
telemetry collectors. These collectors use the common telemetry
schema and shared collector delivery infrastructure.

### 4.3 Cloud Infrastructure Collectors

Cloud provider adapters are implemented for:

- AWS CloudWatch EC2 metrics.
- Azure Monitor virtual machine metrics.
- Google Cloud Monitoring virtual machine metrics.

The cloud collector factory configures provider clients and adapters
from environment variables. Cloud telemetry uses dedicated persistent
storage and the shared delivery and retry infrastructure.

Provider credentials are supplied through the respective cloud SDK
credential mechanisms. Telrynox collector API-key authentication is
separate from cloud provider authentication.

Cloud adapter and orchestration tests use mocked provider responses.
Live AWS, Azure and Google Cloud connectivity has not yet been verified.

## 5. API Layer

The backend is implemented using FastAPI.

### 5.1 Public Endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/` | API welcome information |
| GET | `/health` | Health check |
| POST | `/auth/login` | Customer login |

### 5.2 Customer JWT-Protected Endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/auth/me` | Current user profile |
| POST | `/predict` | Single anomaly prediction |
| POST | `/predict/batch` | Batch anomaly predictions |
| GET | `/alerts` | Retrieve customer alerts |
| GET | `/alerts/stats` | Customer alert statistics |
| GET | `/telemetry` | Retrieve customer telemetry |

Customer-facing endpoints derive the customer identity from the authenticated user.

### 5.3 Collector-Protected Endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/telemetry` | Single telemetry ingestion |
| POST | `/telemetry/batch` | Batch telemetry ingestion |

Collectors authenticate using registered API keys.

The batch endpoint verifies that the submitted collector identifier matches the authenticated collector.

### 5.4 Batch Idempotency

The batch ingestion endpoint generates a deterministic payload hash.

When an already processed batch is submitted again:

- The same batch ID and payload return the existing acknowledgement.
- The same batch ID with different content returns HTTP 409.
- Duplicate telemetry records are not inserted.

Telemetry records and batch registration are committed within the same database transaction.

## 6. Authentication and Multi-Tenant Security

Telrynox uses customer-based data isolation.

### 6.1 Customer Authentication

Customer users authenticate using:

- Customer ID.
- Email address.
- Password.

Passwords are hashed using Argon2.

Successful authentication returns a signed JWT access token.

Current token configuration:

- Signing algorithm: HS256.
- Token expiration: 30 minutes.
- Signing secret: `TELRYNOX_JWT_SECRET`.

The current user is verified against the database when accessing protected endpoints.

### 6.2 Collector Authentication

Infrastructure collectors authenticate using registered API keys.

Collector API keys are stored as SHA-256 hashes in the database.

Only active, registered collectors can submit telemetry.

### 6.3 Tenant Isolation

Customer ownership is enforced across telemetry and anomaly alerts.

The database stores customer ownership for telemetry records and collector registrations.

A composite foreign key ensures that a telemetry record cannot reference a collector belonging to another customer.

Customer-facing retrieval operations filter data by the authenticated user's customer ID.

This prevents one customer from retrieving another customer's telemetry or anomaly alerts through the implemented customer-facing endpoints.

## 7. Database Layer

PostgreSQL is the persistent storage layer.

SQLAlchemy provides database models and query operations.

Alembic manages database schema migrations.

### 7.1 Main Database Tables

| Table | Purpose |
|---|---|
| customers | Customer or tenant records |
| users | Customer user accounts |
| collectors | Registered infrastructure collectors |
| telemetry_metrics | Stored infrastructure measurements |
| telemetry_batches | Processed batch registry |
| anomaly_alerts | Stored anomaly prediction results |

### 7.2 Database Integrity

The database implements:

- Customer ownership relationships.
- Collector registration constraints.
- Composite collector/customer ownership enforcement.
- Unique customer and user relationships.
- Batch uniqueness per collector.
- Telemetry-to-collector foreign-key relationships.

Historical telemetry records without a collector identifier remain supported for backward compatibility.

## 8. Feature Engineering Layer

The telemetry feature-engineering pipeline transforms raw telemetry into structured numerical features.

Current capabilities include:

- Timestamp normalization.
- Telemetry quality checks.
- Duplicate observation detection.
- Metric aggregation.
- Network interface aggregation.
- Time-series session identification.
- Rolling mean and maximum calculations.
- Rolling standard deviation.
- CPU and memory change calculations.
- CPU spike indicators.
- Memory growth indicators.

Raw telemetry and engineered features are maintained as separate processing stages.

The integration script retrieves customer-scoped telemetry from the API and applies the feature-engineering pipeline.

Automatic continuous production feature processing is not yet implemented.

## 9. Machine Learning Layer

The initial anomaly detection engine was developed using the ServerMachineDataset.

Three algorithms were evaluated:

- Isolation Forest.
- Local Outlier Factor.
- One-Class SVM.

Isolation Forest was selected as the champion model.

### Champion Configuration

- `n_estimators`: 300
- `max_samples`: 0.8

### Holdout Evaluation

| Metric | Result |
|---|---:|
| Precision | 29.47% |
| Recall | 93.62% |
| F1 Score | 44.83% |
| F2 Score | 65.22% |
| Accuracy | 78.20% |

The model prioritises anomaly detection recall. Its relatively low precision indicates that false-positive alerts remain an important area for improvement.

The existing prediction service is exposed through the FastAPI prediction endpoints.

## 10. Experiment Tracking

MLflow is used to track:

- Model experiments.
- Model parameters.
- Evaluation metrics.
- Model artifacts.
- Model comparison and selection.

Local MLflow tracking data is maintained separately and excluded from Git version control.

Trained model artifacts are managed using Git LFS.

## 11. Containerisation and Deployment

Docker packages the FastAPI application and its Python dependencies.

Docker Compose manages:

- Telrynox API.
- PostgreSQL database.

The PostgreSQL database uses a persistent Docker volume.

Environment-specific configuration is supplied through environment variables.

Alembic and the migration scripts are included in the Docker image. The API container uses the Docker service hostname `database` to connect to PostgreSQL. The current database migration state has been verified at `e25e6d92fd67`.

## 12. Project Structure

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
│   ├── check_tenant_users.py
│   ├── create_admin.py
│   ├── create_test_tenant_user.py
│   ├── register_collector.py
│   └── verify_collector_data.py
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

## 13. Security and Configuration

- Actual environment credentials are stored in a local `.env` file.
- `.env` is excluded from Git.
- `.env.example` provides a safe configuration template.
- JWT signing secrets and collector API keys are not committed.
- Raw datasets and local MLflow tracking data are excluded according to Git ignore rules.
- Trained model files are managed through Git LFS.
- Customer ownership is enforced using authenticated identities and database constraints.

## 14. Future Architecture

The following capabilities remain planned.

### Infrastructure Monitoring

- Application and database monitoring.
- Live cloud provider connection and deployment verification.
- Additional infrastructure integrations and source-specific monitoring.

### Intelligence Layer

- Continuous feature processing.
- ML models trained on real infrastructure telemetry.
- Model selection based on telemetry source.
- Intelligent alert filtering and severity.
- Alert correlation and incident history.
- LLM-powered alert explanations.
- Evidence-grounded incident investigation.

### Customer Product Layer

- Infrastructure onboarding.
- Customer-facing monitoring dashboard.
- Alert notifications.
- Customer management and administration.
- Production deployment and documentation.

## 15. Long-Term Architectural Direction

The intended long-term architecture is:

```text
Infrastructure Sources
        |
        v
Source-Specific Collectors
        |
        v
Collector Authentication
        |
        v
Unified Telemetry Ingestion
        |
        v
Validation and Tenant Ownership
        |
        v
Telemetry Storage
        |
        v
Feature Engineering
        |
        v
ML Anomaly Detection
        |
        v
Intelligent Alert Management
        |
        v
GenAI Intelligence Layer
        |
        v
Customer-Facing Dashboard
```

The existing anomaly detection engine will be preserved as the initial ML foundation while the platform expands to support additional infrastructure telemetry sources.
