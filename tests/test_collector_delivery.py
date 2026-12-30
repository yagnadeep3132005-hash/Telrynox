
import requests
import pytest

from datetime import datetime, timezone

from src.telemetry import server_collector
from src.telemetry import telemetry_storage


@pytest.fixture
def isolated_storage(tmp_path, monkeypatch):

    monkeypatch.setattr(
        telemetry_storage,
        "TELEMETRY_DIR",
        tmp_path
    )

    monkeypatch.setattr(
        telemetry_storage,
        "PENDING_QUEUE_FILE",
        tmp_path / "pending_batches.json"
    )

    monkeypatch.setattr(
        telemetry_storage,
        "RETRY_STATE_FILE",
        tmp_path / "retry_state.json"
    )

    monkeypatch.setattr(
        telemetry_storage,
        "DEAD_LETTER_FILE",
        tmp_path / "dead_letter_batches.json"
    )


@pytest.fixture
def sample_batch():
    return {
        "batch_id": "retry-test-001",
        "collector_id": server_collector.COLLECTOR_ID,
        "records": [
            {
                "metric_name": "cpu_usage",
                "metric_value": 45.5
            }
        ]
    }


def test_failed_transmission_keeps_batch_in_queue(
    isolated_storage,
    sample_batch,
    monkeypatch
):

    telemetry_storage.enqueue_pending_batch(sample_batch)

    monkeypatch.setattr(
        server_collector,
        "send_batch",
        lambda batch: False
    )

    server_collector.transmit_pending_batches()

    remaining = telemetry_storage.load_pending_batches()

    assert len(remaining) == 1
    assert remaining[0]["batch_id"] == sample_batch["batch_id"]


def test_successful_retry_removes_same_batch_from_queue(
    isolated_storage,
    sample_batch,
    monkeypatch
):

    telemetry_storage.enqueue_pending_batch(sample_batch)

    attempted_batch_ids = []

    def simulated_send(batch):

        attempted_batch_ids.append(batch["batch_id"])

        return len(attempted_batch_ids) == 2

    monkeypatch.setattr(
        server_collector,
        "send_batch",
        simulated_send
    )

    # First attempt: failure.
    server_collector.transmit_pending_batches()

    assert len(telemetry_storage.load_pending_batches()) == 1

    # Second attempt: success.
    server_collector.transmit_pending_batches()

    assert len(telemetry_storage.load_pending_batches()) == 0

    assert attempted_batch_ids == [
        sample_batch["batch_id"],
        sample_batch["batch_id"]
    ]


@pytest.mark.parametrize(
    "status_code",
    [401, 403, 422]
)
def test_permanent_http_errors_move_batch_to_dead_letter(
    isolated_storage,
    sample_batch,
    monkeypatch,
    status_code
):

    telemetry_storage.enqueue_pending_batch(sample_batch)

    def simulated_post(*args, **kwargs):

        response = requests.Response()
        response.status_code = status_code
        response.url = server_collector.API_URL

        raise requests.HTTPError(
            f"HTTP {status_code}",
            response=response
        )

    monkeypatch.setattr(
        server_collector.requests,
        "post",
        simulated_post
    )

    result = server_collector.send_batch(sample_batch)

    assert result is False

    assert telemetry_storage.load_pending_batches() == []

    dead_letters = telemetry_storage.load_dead_letter_batches()

    assert len(dead_letters) == 1
    assert dead_letters[0]["batch"]["batch_id"] == sample_batch["batch_id"]
    assert dead_letters[0]["status_code"] == status_code


def test_http_429_respects_retry_after(
    isolated_storage,
    sample_batch,
    monkeypatch
):

    def simulated_post(*args, **kwargs):

        response = requests.Response()
        response.status_code = 429
        response.url = server_collector.API_URL
        response.headers["Retry-After"] = "30"

        raise requests.HTTPError(
            "Too many requests",
            response=response
        )

    monkeypatch.setattr(
        server_collector.requests,
        "post",
        simulated_post
    )

    result = server_collector.send_batch(sample_batch)

    assert result is False

    state = telemetry_storage.get_retry_state(
        sample_batch["batch_id"]
    )

    assert state["attempts"] == 1

    retry_time = datetime.fromisoformat(
        state["next_retry_at"]
    )

    remaining_seconds = (
        retry_time - datetime.now(timezone.utc)
    ).total_seconds()

    assert 28 <= remaining_seconds <= 30


def test_http_500_schedules_exponential_retry(
    isolated_storage,
    sample_batch,
    monkeypatch
):

    def simulated_post(*args, **kwargs):

        response = requests.Response()
        response.status_code = 500
        response.url = server_collector.API_URL

        raise requests.HTTPError(
            "Internal server error",
            response=response
        )

    monkeypatch.setattr(
        server_collector.requests,
        "post",
        simulated_post
    )

    result = server_collector.send_batch(sample_batch)

    assert result is False

    state = telemetry_storage.get_retry_state(
        sample_batch["batch_id"]
    )

    assert state["attempts"] == 1

    retry_time = datetime.fromisoformat(
        state["next_retry_at"]
    )

    remaining_seconds = (
        retry_time - datetime.now(timezone.utc)
    ).total_seconds()

    assert 3 <= remaining_seconds <= 5


def test_connection_timeout_schedules_retry(
    isolated_storage,
    sample_batch,
    monkeypatch
):

    def simulated_post(*args, **kwargs):
        raise requests.Timeout("Connection timed out")

    monkeypatch.setattr(
        server_collector.requests,
        "post",
        simulated_post
    )

    result = server_collector.send_batch(sample_batch)

    assert result is False

    state = telemetry_storage.get_retry_state(
        sample_batch["batch_id"]
    )

    assert state["attempts"] == 1
    assert state["next_retry_at"] is not None
    assert "timed out" in state["last_error"].lower()


def test_successful_delivery_clears_retry_state(
    isolated_storage,
    sample_batch,
    monkeypatch
):

    telemetry_storage.enqueue_pending_batch(sample_batch)

    # Create an existing retry state.
    telemetry_storage.update_retry_state(
        batch_id=sample_batch["batch_id"],
        attempts=2,
        next_retry_at=datetime.now(timezone.utc).isoformat(),
        last_error="Previous server error"
    )

    class SuccessfulResponse:

        def raise_for_status(self):
            pass

        def json(self):
            return {
                "status": "accepted",
                "collector_id": server_collector.COLLECTOR_ID,
                "total_records": len(sample_batch["records"]),
                "duplicate": False
            }

    monkeypatch.setattr(
        server_collector.requests,
        "post",
        lambda *args, **kwargs: SuccessfulResponse()
    )

    server_collector.transmit_pending_batches()

    assert telemetry_storage.load_pending_batches() == []

    state = telemetry_storage.get_retry_state(
        sample_batch["batch_id"]
    )

    assert state["attempts"] == 0
    assert state["next_retry_at"] is None

def test_reconciliation_removes_retry_state_without_pending_batch(
    isolated_storage,
):

    telemetry_storage.update_retry_state(
        batch_id="orphan-batch-001",
        attempts=2,
        next_retry_at=datetime.now(timezone.utc).isoformat(),
        last_error="Previous server error"
    )

    assert len(telemetry_storage.load_retry_state()) == 1

    removed = telemetry_storage.reconcile_retry_states(set())

    assert removed == 1
    assert telemetry_storage.load_retry_state() == []


def test_reconciliation_preserves_retry_state_for_pending_batch(
    isolated_storage,
    sample_batch,
):

    telemetry_storage.enqueue_pending_batch(sample_batch)

    telemetry_storage.update_retry_state(
        batch_id=sample_batch["batch_id"],
        attempts=2,
        next_retry_at=datetime.now(timezone.utc).isoformat(),
        last_error="Previous server error"
    )

    removed = telemetry_storage.reconcile_retry_states(
        {sample_batch["batch_id"]}
    )

    assert removed == 0

    state = telemetry_storage.get_retry_state(
        sample_batch["batch_id"]
    )

    assert state["attempts"] == 2


def test_transmission_cleans_orphan_retry_state_with_empty_queue(
    isolated_storage,
    monkeypatch,
):

    telemetry_storage.update_retry_state(
        batch_id="orphan-batch-002",
        attempts=1,
        next_retry_at=datetime.now(timezone.utc).isoformat(),
        last_error="Previous server error"
    )

    send_called = False

    def simulated_send(batch):
        nonlocal send_called
        send_called = True
        return True

    monkeypatch.setattr(
        server_collector,
        "send_batch",
        simulated_send
    )

    server_collector.transmit_pending_batches()

    assert telemetry_storage.load_pending_batches() == []
    assert telemetry_storage.load_retry_state() == []
    assert send_called is False
