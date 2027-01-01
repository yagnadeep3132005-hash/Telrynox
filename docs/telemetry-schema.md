# Telrynox - Unified Telemetry Schema

## 1. Objective

The unified telemetry schema provides a standard structure
for collecting and representing measurements from different
infrastructure sources.

It allows Telrynox to process telemetry from servers,
websites, containers, and cloud infrastructure through
a common ingestion and processing pipeline.

## 2. Supported Source Types

The telemetry schema supports the following source types:

- Server
- Website
- Container
- Cloud

These source categories are represented by the common
telemetry schema. Implemented collectors include Windows and Linux
server collectors, Docker and Kubernetes collectors, website monitoring,
and cloud provider adapters.

## 3. Telemetry Record Fields

Every telemetry record follows the same structure.

| Field | Type | Description |
|---|---|---|
| timestamp | Aware datetime | Time when the measurement was collected |
| source_type | String | server, website, container, or cloud |
| entity_id | String | Identifier of the monitored resource |
| metric_name | String | Name of the measured metric |
| metric_value | Finite float | Numeric measurement |
| unit | String | Unit of measurement |
| hostname | Optional string | Host or resource name |
| tags | Dictionary | Additional string-based metadata |

### Validation Rules

- Unknown fields are rejected.
- Timestamps must include timezone information.
- Metric values must be finite numbers.
- Entity IDs must contain between 1 and 255 characters.
- Metric names must contain between 1 and 100 characters.
- Units must contain between 1 and 50 characters.
- Hostnames are optional and limited to 255 characters.
- Tags must be a dictionary of string keys and values.

## 4. Telemetry Batch Structure

Telemetry records are submitted in batches.

Each batch contains:

| Field | Description |
|---|---|
| batch_id | Unique UUID identifying the batch |
| collector_id | Registered collector identifier |
| records | List of telemetry records |

Validation rules:

- A batch must contain at least one record.
- A batch can contain a maximum of 1,000 records.
- Unknown batch fields are rejected.
- The collector must be authenticated.
- The authenticated collector must match the collector_id
  supplied in the batch.

## 5. Multi-Tenant Data Ownership

Telrynox uses customer-based data isolation.

The customer_id is not supplied as a trusted field
inside the telemetry record or batch payload.

Instead, customer ownership is derived on the server
from the authenticated collector.

The database stores customer ownership with telemetry
records and collector registrations.

A composite foreign key ensures that a telemetry record's
collector belongs to the same customer as the record.

Historical telemetry records without a collector_id
are permitted for backward compatibility.

Customer-facing telemetry retrieval is restricted
to the authenticated user's customer.

## 6. Example Server Metrics

- cpu_usage
- memory_usage
- disk_usage
- network_bytes_sent
- network_bytes_received
- network_upload_bytes_per_sec
- network_download_bytes_per_sec

## 7. Example Website Metrics

- availability
- response_time
- http_status_code
- request_failure_rate

## 8. Example Container Metrics

- cpu_usage
- memory_usage
- container_restarts
- container_health

## 9. Data Processing Pipeline

The telemetry processing pipeline follows these stages:

1. Collect infrastructure measurements.
2. Validate incoming telemetry records.
3. Authenticate the collector.
4. Associate telemetry with the correct customer.
5. Store validated telemetry in PostgreSQL.
6. Retrieve telemetry through customer-scoped API endpoints.
7. Perform data-quality checks.
8. Transform raw telemetry into numerical features.

Raw telemetry and engineered ML features are maintained
as separate processing stages.

## 10. Current Implementation Status

Implemented:

- Unified telemetry Pydantic schemas.
- Telemetry batch validation.
- Authenticated collector ingestion.
- Customer-based telemetry ownership.
- Database-level collector/customer ownership enforcement.
- Customer-scoped telemetry retrieval.
- Batch idempotency.
- Windows and Linux server telemetry collection.
- Docker container and Kubernetes telemetry collection.
- Website monitoring and persistent monitoring history.
- AWS CloudWatch, Azure Monitor and Google Cloud Monitoring adapters.
- Cloud collector orchestration and environment-based configuration.
- Dedicated cloud telemetry storage.
- Shared delivery, retry and dead-letter handling.
- Telemetry quality checks and feature engineering.

Cloud provider adapter and orchestration tests use mocked SDK responses.
Live cloud provider connectivity has not yet been verified.

Remaining work:

- Live cloud provider authentication and telemetry verification.
- Additional source-specific feature pipelines.
- Automatic integration of live telemetry with the anomaly detection engine.
