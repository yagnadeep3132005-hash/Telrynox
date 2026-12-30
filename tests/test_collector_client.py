import uuid
from unittest.mock import Mock

from src.telemetry import collector_client
import pytest

def test_create_telemetry_batch():
    record = Mock()
    record.model_dump.return_value = {
        "metric_name": "cpu_usage",
        "metric_value": 45.5,
    }

    batch = collector_client.create_telemetry_batch(
        records=[record],
        collector_id="linux-collector-001",
    )

    assert batch["collector_id"] == "linux-collector-001"
    assert batch["records"] == [
        {
            "metric_name": "cpu_usage",
            "metric_value": 45.5,
        }
    ]

    # Confirm batch ID is a valid UUID.
    uuid.UUID(batch["batch_id"])


def test_create_telemetry_batch_generates_unique_ids():
    first = collector_client.create_telemetry_batch([], "collector-1")
    second = collector_client.create_telemetry_batch([], "collector-1")

    assert first["batch_id"] != second["batch_id"]


def test_send_batch_success(monkeypatch):
    batch = {
        "batch_id": str(uuid.uuid4()),
        "collector_id": "linux-collector-001",
        "records": [{"metric_name": "cpu_usage"}],
    }

    mock_response = Mock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "status": "accepted",
        "collector_id": "linux-collector-001",
        "total_records": 1,
    }

    mock_post = Mock(return_value=mock_response)
    monkeypatch.setattr(collector_client.requests, "post", mock_post)

    result = collector_client.send_batch(
        batch=batch,
        api_url="http://localhost:8000/telemetry/batch",
        collector_id="linux-collector-001",
        headers={"Authorization": "Bearer test-key"},
    )

    assert result is True
    mock_post.assert_called_once()


def test_send_batch_uses_supplied_configuration(monkeypatch):
    batch = {
        "batch_id": str(uuid.uuid4()),
        "collector_id": "linux-collector-002",
        "records": [{"metric_name": "memory_usage"}],
    }

    mock_response = Mock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "status": "accepted",
        "collector_id": "linux-collector-002",
        "total_records": 1,
    }

    mock_post = Mock(return_value=mock_response)
    monkeypatch.setattr(collector_client.requests, "post", mock_post)

    collector_client.send_batch(
        batch=batch,
        api_url="http://example.com/telemetry/batch",
        collector_id="linux-collector-002",
        headers={"Authorization": "Bearer another-test-key"},
    )

    args, kwargs = mock_post.call_args

    assert args[0] == "http://example.com/telemetry/batch"
    assert kwargs["headers"]["Authorization"] == (
        "Bearer another-test-key"
    )

@pytest.mark.parametrize(
    "invalid_response",
    [[], None, "invalid response", 123],
)
def test_send_batch_retries_when_api_returns_non_object_json(
    monkeypatch,
    invalid_response,
):
    batch = {
        "batch_id": str(uuid.uuid4()),
        "collector_id": "linux-collector-001",
        "records": [{"metric_name": "cpu_usage"}],
    }

    mock_response = Mock()
    mock_response.raise_for_status.return_value = None
    mock_response.json.return_value = invalid_response

    monkeypatch.setattr(
        collector_client.requests,
        "post",
        Mock(return_value=mock_response),
    )

    retry_mock = Mock()

    monkeypatch.setattr(
        collector_client,
        "schedule_batch_retry",
        retry_mock,
    )

    result = collector_client.send_batch(
        batch=batch,
        api_url="http://localhost:8000/telemetry/batch",
        collector_id="linux-collector-001",
        headers={"Authorization": "Bearer test-key"},
    )

    assert result is False
    retry_mock.assert_called_once()

@pytest.mark.parametrize(
    "invalid_acknowledgement",
    [
        {
            "status": "accepted",
            "total_records": 2,
            "collector_id": "linux-collector-001",
        },
        {
            "status": "accepted",
            "total_records": 1,
            "collector_id": "wrong-collector",
        },
        {
            "status": "rejected",
            "total_records": 1,
            "collector_id": "linux-collector-001",
        },
    ],
)
def test_send_batch_retries_when_acknowledgement_is_invalid(
    monkeypatch,
    invalid_acknowledgement,
):
    batch = {
        "batch_id": str(uuid.uuid4()),
        "collector_id": "linux-collector-001",
        "records": [{"metric_name": "cpu_usage"}],
    }

    mock_response = Mock()
    mock_response.raise_for_status.return_value = None
    mock_response.json.return_value = invalid_acknowledgement

    monkeypatch.setattr(
        collector_client.requests,
        "post",
        Mock(return_value=mock_response),
    )

    retry_mock = Mock()

    monkeypatch.setattr(
        collector_client,
        "schedule_batch_retry",
        retry_mock,
    )

    result = collector_client.send_batch(
        batch=batch,
        api_url="http://localhost:8000/telemetry/batch",
        collector_id="linux-collector-001",
        headers={"Authorization": "Bearer test-key"},
    )

    assert result is False
    retry_mock.assert_called_once()
