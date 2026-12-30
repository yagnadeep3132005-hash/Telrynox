
import os
import uuid
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from src.api.main import app
from src.database.models import AnomalyAlert, TelemetryMetric


client = TestClient(app)


# --------------------------------------------------
# 1. Authentication helper
# --------------------------------------------------

def get_auth_headers(customer_id, email_env, password_env):

    email = os.getenv(email_env)
    password = os.getenv(password_env)

    assert email, f"Missing environment variable: {email_env}"
    assert password, f"Missing environment variable: {password_env}"

    response = client.post(
        "/auth/login",
        json={
            "customer_id": customer_id,
            "email": email,
            "password": password
        }
    )

    assert response.status_code == 200, response.text

    token = response.json()["access_token"]

    return {
        "Authorization": f"Bearer {token}"
    }


# --------------------------------------------------
# 2. Create temporary records for tenant isolation
# --------------------------------------------------

def create_tenant_isolation_records(db_session):

    customer_a_entity = "isolation-test-customer-a-server"
    customer_b_entity = "isolation-test-customer-b-server"

    customer_a_alert = AnomalyAlert(
        customer_id="dev-customer-001",
        prediction=1,
        anomaly=True,
        anomaly_score=0.85,
        threshold=0.50,
        message="Customer A isolation test alert"
    )

    customer_b_alert = AnomalyAlert(
        customer_id="tenant-test-002",
        prediction=1,
        anomaly=True,
        anomaly_score=0.90,
        threshold=0.50,
        message="Customer B isolation test alert"
    )

    customer_a_telemetry = TelemetryMetric(
        customer_id="dev-customer-001",
        collector_id=None,
        timestamp=datetime.now(timezone.utc),
        source_type="server",
        entity_id=customer_a_entity,
        metric_name="cpu_usage",
        metric_value=45.5,
        unit="percent",
        hostname="customer-a-test-server",
        tags={"environment": "testing"}
    )

    customer_b_telemetry = TelemetryMetric(
        customer_id="tenant-test-002",
        collector_id=None,
        timestamp=datetime.now(timezone.utc),
        source_type="server",
        entity_id=customer_b_entity,
        metric_name="cpu_usage",
        metric_value=75.5,
        unit="percent",
        hostname="customer-b-test-server",
        tags={"environment": "testing"}
    )

    db_session.add_all([
        customer_a_alert,
        customer_b_alert,
        customer_a_telemetry,
        customer_b_telemetry
    ])

    # Generate database IDs without committing the outer transaction.
    db_session.flush()

    return {
        "customer_a_entity": customer_a_entity,
        "customer_b_entity": customer_b_entity,
        "customer_a_alert_id": customer_a_alert.id,
        "customer_b_alert_id": customer_b_alert.id
    }


# --------------------------------------------------
# 3. Health endpoint
# --------------------------------------------------

def test_health_endpoint():

    response = client.get("/health")

    assert response.status_code == 200

    assert response.json() == {
        "status": "healthy",
        "application": "Telrynox"
    }


# --------------------------------------------------
# 4. Protected endpoints
# --------------------------------------------------

def test_protected_endpoints_require_authentication():

    protected_endpoints = [
        "/auth/me",
        "/telemetry",
        "/alerts",
        "/alerts/stats"
    ]

    for endpoint in protected_endpoints:

        response = client.get(endpoint)

        assert response.status_code in (401, 403), (
            f"{endpoint} was accessible without authentication"
        )


# --------------------------------------------------
# 5. Invalid login
# --------------------------------------------------

def test_login_rejects_invalid_credentials():

    response = client.post(
        "/auth/login",
        json={
            "customer_id": "dev-customer-001",
            "email": "invalid-user@example.com",
            "password": "WrongPassword123!"
        }
    )

    assert response.status_code == 401

    assert response.json()["detail"] == (
        "Invalid customer ID, email or password"
    )


# --------------------------------------------------
# 6. Successful login
# --------------------------------------------------

def test_login_success():

    headers = get_auth_headers(
        "dev-customer-001",
        "TELRYNOX_TEST_A_EMAIL",
        "TELRYNOX_TEST_A_PASSWORD"
    )

    assert headers["Authorization"].startswith("Bearer ")


# --------------------------------------------------
# 7. Authenticated user profile
# --------------------------------------------------

def test_authenticated_user_profile():

    headers = get_auth_headers(
        "dev-customer-001",
        "TELRYNOX_TEST_A_EMAIL",
        "TELRYNOX_TEST_A_PASSWORD"
    )

    response = client.get(
        "/auth/me",
        headers=headers
    )

    assert response.status_code == 200
    assert response.json()["customer_id"] == "dev-customer-001"
    assert response.json()["role"] == "admin"


# --------------------------------------------------
# 8. Customer A cannot access Customer B data
# --------------------------------------------------

def test_customer_a_cannot_access_customer_b_data(db_session):

    records = create_tenant_isolation_records(db_session)

    customer_a_headers = get_auth_headers(
        "dev-customer-001",
        "TELRYNOX_TEST_A_EMAIL",
        "TELRYNOX_TEST_A_PASSWORD"
    )

    # Customer A can access its own telemetry.
    own_response = client.get(
        "/telemetry",
        params={
            "entity_id": records["customer_a_entity"]
        },
        headers=customer_a_headers
    )

    assert own_response.status_code == 200
    assert own_response.json()["total_records"] == 1

    # Customer A cannot access Customer B telemetry.
    foreign_response = client.get(
        "/telemetry",
        params={
            "entity_id": records["customer_b_entity"]
        },
        headers=customer_a_headers
    )

    assert foreign_response.status_code == 200
    assert foreign_response.json()["total_records"] == 0

    # Customer A must not receive Customer B's alert.
    alerts_response = client.get(
        "/alerts",
        headers=customer_a_headers
    )

    assert alerts_response.status_code == 200

    returned_alert_ids = {
        alert["id"]
        for alert in alerts_response.json()
    }

    assert records["customer_a_alert_id"] in returned_alert_ids
    assert records["customer_b_alert_id"] not in returned_alert_ids


# --------------------------------------------------
# 9. Customer B cannot access Customer A data
# --------------------------------------------------

def test_customer_b_cannot_access_customer_a_data(db_session):

    records = create_tenant_isolation_records(db_session)

    customer_b_headers = get_auth_headers(
        "tenant-test-002",
        "TELRYNOX_TEST_B_EMAIL",
        "TELRYNOX_TEST_B_PASSWORD"
    )

    # Customer B can access its own telemetry.
    own_response = client.get(
        "/telemetry",
        params={
            "entity_id": records["customer_b_entity"]
        },
        headers=customer_b_headers
    )

    assert own_response.status_code == 200
    assert own_response.json()["total_records"] == 1

    # Customer B cannot access Customer A telemetry.
    foreign_response = client.get(
        "/telemetry",
        params={
            "entity_id": records["customer_a_entity"]
        },
        headers=customer_b_headers
    )

    assert foreign_response.status_code == 200
    assert foreign_response.json()["total_records"] == 0

    # Customer B must not receive Customer A's alert.
    alerts_response = client.get(
        "/alerts",
        headers=customer_b_headers
    )

    assert alerts_response.status_code == 200

    returned_alert_ids = {
        alert["id"]
        for alert in alerts_response.json()
    }

    assert records["customer_b_alert_id"] in returned_alert_ids
    assert records["customer_a_alert_id"] not in returned_alert_ids


# --------------------------------------------------
# 10. Invalid collector API key
# --------------------------------------------------

def test_telemetry_batch_rejects_invalid_collector_key():

    response = client.post(
        "/telemetry/batch",
        headers={
            "Authorization": "Bearer invalid-collector-api-key"
        },
        json={
            "collector_id": "windows-server-collector-001",
            "records": [
                {
                    "timestamp": "2026-12-27T12:00:00Z",
                    "source_type": "server",
                    "entity_id": "test-server",
                    "metric_name": "cpu_usage",
                    "metric_value": 45.5,
                    "unit": "percent"
                }
            ]
        }
    )

    assert response.status_code == 401


# --------------------------------------------------
# 11. Collector ID mismatch
# --------------------------------------------------

def test_collector_id_mismatch_rejected():

    api_key = os.getenv("TELRYNOX_COLLECTOR_API_KEY")

    assert api_key, "Collector API key is not configured"

    response = client.post(
        "/telemetry/batch",
        headers={
            "Authorization": f"Bearer {api_key}"
        },
        json={
            "batch_id": "550e8400-e29b-41d4-a716-446655440001",
            "collector_id": "unauthorized-collector-999",
            "records": [
                {
                    "timestamp": "2026-12-27T12:00:00Z",
                    "source_type": "server",
                    "entity_id": "test-server",
                    "metric_name": "cpu_usage",
                    "metric_value": 45.5,
                    "unit": "percent"
                }
            ]
        }
    )

    assert response.status_code == 403

    assert response.json()["detail"] == (
        "Collector ID does not match authenticated collector"
    )


# --------------------------------------------------
# 12. Successful collector telemetry ingestion
# --------------------------------------------------

def test_authenticated_collector_can_ingest_telemetry():

    api_key = os.getenv("TELRYNOX_COLLECTOR_API_KEY")

    assert api_key, "Collector API key is not configured"

    response = client.post(
        "/telemetry/batch",
        headers={
            "Authorization": f"Bearer {api_key}"
        },
        json={
            "batch_id": str(uuid.uuid4()),
            "collector_id": "windows-server-collector-001",
            "records": [
                {
                    "timestamp": "2026-12-27T12:00:00Z",
                    "source_type": "server",
                    "entity_id": "automated-test-server-001",
                    "metric_name": "cpu_usage",
                    "metric_value": 45.5,
                    "unit": "percent",
                    "hostname": "automated-test-server",
                    "tags": {
                        "environment": "testing"
                    }
                }
            ]
        }
    )

    assert response.status_code == 200

    data = response.json()

    assert data["message"] == "Telemetry batch stored successfully"
    assert data["status"] == "accepted"
    assert data["collector_id"] == "windows-server-collector-001"
    assert data["total_records"] == 1
    assert len(data["telemetry_ids"]) == 1


# --------------------------------------------------
# 13. Duplicate batch submission
# --------------------------------------------------

def test_duplicate_batch_does_not_create_duplicate_telemetry(db_session):

    api_key = os.getenv("TELRYNOX_COLLECTOR_API_KEY")
    assert api_key, "Collector API key is not configured"

    payload = {
        "batch_id": "650e8400-e29b-41d4-a716-446655440001",
        "collector_id": "windows-server-collector-001",
        "records": [
            {
                "timestamp": "2026-12-27T12:00:00Z",
                "source_type": "server",
                "entity_id": "idempotency-test-server-001",
                "metric_name": "cpu_usage",
                "metric_value": 45.5,
                "unit": "percent"
            }
        ]
    }

    headers = {
        "Authorization": f"Bearer {api_key}"
    }

    # First submission.
    first_response = client.post(
        "/telemetry/batch",
        headers=headers,
        json=payload
    )

    assert first_response.status_code == 200
    first_data = first_response.json()

    assert first_data["duplicate"] is False

    # Submit exactly the same batch again.
    second_response = client.post(
        "/telemetry/batch",
        headers=headers,
        json=payload
    )

    assert second_response.status_code == 200
    second_data = second_response.json()

    assert second_data["duplicate"] is True

    # Both responses must reference the same telemetry records.
    assert (
        first_data["telemetry_ids"]
        == second_data["telemetry_ids"]
    )


# --------------------------------------------------
# 14. Reused batch ID with modified payload
# --------------------------------------------------

def test_batch_id_reuse_with_different_payload_returns_409(db_session):

    api_key = os.getenv("TELRYNOX_COLLECTOR_API_KEY")
    assert api_key, "Collector API key is not configured"

    headers = {
        "Authorization": f"Bearer {api_key}"
    }

    payload = {
        "batch_id": "650e8400-e29b-41d4-a716-446655440002",
        "collector_id": "windows-server-collector-001",
        "records": [
            {
                "timestamp": "2026-12-27T12:00:00Z",
                "source_type": "server",
                "entity_id": "idempotency-test-server-002",
                "metric_name": "cpu_usage",
                "metric_value": 45.5,
                "unit": "percent"
            }
        ]
    }

    # Submit the original batch.
    first_response = client.post(
        "/telemetry/batch",
        headers=headers,
        json=payload
    )

    assert first_response.status_code == 200

    # Change the metric value but reuse the same batch ID.
    modified_payload = {
        **payload,
        "records": [
            {
                **payload["records"][0],
                "metric_value": 85.5
            }
        ]
    }

    second_response = client.post(
        "/telemetry/batch",
        headers=headers,
        json=modified_payload
    )

    assert second_response.status_code == 409

    assert second_response.json()["detail"] == (
        "Batch ID already used with a different payload"
    )


# --------------------------------------------------
# 15. Verify database record count after retry
# --------------------------------------------------

def test_duplicate_batch_does_not_increase_database_count(db_session):

    api_key = os.getenv("TELRYNOX_COLLECTOR_API_KEY")
    assert api_key, "Collector API key is not configured"

    entity_id = "idempotency-test-server-003"

    payload = {
        "batch_id": "650e8400-e29b-41d4-a716-446655440003",
        "collector_id": "windows-server-collector-001",
        "records": [
            {
                "timestamp": "2026-12-27T12:00:00Z",
                "source_type": "server",
                "entity_id": entity_id,
                "metric_name": "memory_usage",
                "metric_value": 65.5,
                "unit": "percent"
            }
        ]
    }

    headers = {
        "Authorization": f"Bearer {api_key}"
    }

    # Count records before submission.
    count_before = db_session.query(TelemetryMetric).filter(
        TelemetryMetric.entity_id == entity_id
    ).count()

    # Submit the batch twice.
    first_response = client.post(
        "/telemetry/batch",
        headers=headers,
        json=payload
    )

    second_response = client.post(
        "/telemetry/batch",
        headers=headers,
        json=payload
    )

    assert first_response.status_code == 200
    assert second_response.status_code == 200

    # Count records after both submissions.
    count_after = db_session.query(TelemetryMetric).filter(
        TelemetryMetric.entity_id == entity_id
    ).count()

    # Only one record should have been inserted.
    assert count_after == count_before + 1

# --------------------------------------------------
# 15. All infrastructure collectors: positive ingestion
# --------------------------------------------------

def test_all_infrastructure_collectors_can_ingest_telemetry(db_session):

    collectors = [
        {
            "name": "Windows",
            "collector_id": "windows-server-collector-001",
            "api_key_env": "TELRYNOX_COLLECTOR_API_KEY",
            "source_type": "server"
        },
        {
            "name": "Linux",
            "collector_id": "linux-server-collector-001",
            "api_key_env": "TELRYNOX_LINUX_COLLECTOR_API_KEY",
            "source_type": "server"
        },
        {
            "name": "Docker",
            "collector_id": "docker-monitor-collector-001",
            "api_key_env": "TELRYNOX_DOCKER_COLLECTOR_API_KEY",
            "source_type": "container"
        },
        {
            "name": "Kubernetes",
            "collector_id": "kubernetes-monitor-collector-001",
            "api_key_env": "TELRYNOX_KUBERNETES_COLLECTOR_API_KEY",
            "source_type": "container"
        }
    ]

    for collector in collectors:

        api_key = os.getenv(collector["api_key_env"])

        assert api_key, (
            f"{collector['name']} API key is not configured"
        )

        payload = {
            "batch_id": str(uuid.uuid4()),
            "collector_id": collector["collector_id"],
            "records": [
                {
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "source_type": collector["source_type"],
                    "entity_id": (
                        f"integration-audit-{collector['collector_id']}"
                    ),
                    "metric_name": "integration_test",
                    "metric_value": 1.0,
                    "unit": "count",
                    "hostname": "integration-audit",
                    "tags": {
                        "environment": "testing",
                        "purpose": "collector_integration_audit"
                    }
                }
            ]
        }

        response = client.post(
            "/telemetry/batch",
            headers={
                "Authorization": f"Bearer {api_key}"
            },
            json=payload
        )

        assert response.status_code == 200, (
            f"{collector['name']} ingestion failed: {response.text}"
        )

        data = response.json()

        assert data["status"] == "accepted"
        assert data["collector_id"] == collector["collector_id"]
        assert data["total_records"] == 1
        assert data["duplicate"] is False
