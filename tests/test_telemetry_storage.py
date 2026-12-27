
from datetime import datetime, timezone, timedelta

import pytest

from src.telemetry import telemetry_storage


@pytest.fixture
def storage_paths(tmp_path, monkeypatch):
    telemetry_dir = tmp_path / "telemetry"
    telemetry_dir.mkdir()

    monkeypatch.setattr(
        telemetry_storage, "TELEMETRY_DIR", telemetry_dir
    )
    monkeypatch.setattr(
        telemetry_storage,
        "PENDING_QUEUE_FILE",
        telemetry_dir / "pending_batches.json"
    )
    monkeypatch.setattr(
        telemetry_storage,
        "RETRY_STATE_FILE",
        telemetry_dir / "retry_state.json"
    )
    monkeypatch.setattr(
        telemetry_storage,
        "DEAD_LETTER_FILE",
        telemetry_dir / "dead_letter_batches.json"
    )

    return telemetry_dir


@pytest.fixture
def sample_batch():
    return {
        "batch_id": "test-batch-001",
        "collector_id": "test-collector",
        "records": [
            {"metric_name": "cpu_usage", "metric_value": 45.5}
        ]
    }


def test_pending_batch_can_be_saved_and_loaded(
    storage_paths, sample_batch
):
    telemetry_storage.enqueue_pending_batch(sample_batch)

    batches = telemetry_storage.load_pending_batches()

    assert len(batches) == 1
    assert batches[0]["batch_id"] == "test-batch-001"


def test_duplicate_batch_is_not_queued_twice(
    storage_paths, sample_batch
):
    telemetry_storage.enqueue_pending_batch(sample_batch)
    telemetry_storage.enqueue_pending_batch(sample_batch)

    batches = telemetry_storage.load_pending_batches()

    assert len(batches) == 1


def test_acknowledged_batch_can_be_removed(
    storage_paths, sample_batch
):
    telemetry_storage.enqueue_pending_batch(sample_batch)

    telemetry_storage.remove_pending_batch(
        "test-batch-001"
    )

    assert telemetry_storage.load_pending_batches() == []


def test_retry_state_can_be_saved_and_loaded(storage_paths):
    retry_time = (
        datetime.now(timezone.utc) + timedelta(seconds=30)
    ).isoformat()

    telemetry_storage.update_retry_state(
        batch_id="test-batch-001",
        attempts=2,
        next_retry_at=retry_time,
        last_error="Temporary server error"
    )

    state = telemetry_storage.get_retry_state(
        "test-batch-001"
    )

    assert state["attempts"] == 2
    assert state["next_retry_at"] == retry_time
    assert state["last_error"] == "Temporary server error"


def test_retry_state_can_be_cleared(storage_paths):
    telemetry_storage.update_retry_state(
        batch_id="test-batch-001",
        attempts=1,
        next_retry_at=datetime.now(timezone.utc).isoformat(),
        last_error="Temporary error"
    )

    telemetry_storage.clear_retry_state(
        "test-batch-001"
    )

    state = telemetry_storage.get_retry_state(
        "test-batch-001"
    )

    assert state["attempts"] == 0
    assert state["next_retry_at"] is None


def test_future_retry_is_not_due(storage_paths):
    future_time = (
        datetime.now(timezone.utc) + timedelta(minutes=5)
    ).isoformat()

    telemetry_storage.update_retry_state(
        batch_id="test-batch-001",
        attempts=1,
        next_retry_at=future_time,
        last_error="Temporary error"
    )

    assert (
        telemetry_storage.is_retry_due("test-batch-001")
        is False
    )


def test_past_retry_is_due(storage_paths):
    past_time = (
        datetime.now(timezone.utc) - timedelta(minutes=5)
    ).isoformat()

    telemetry_storage.update_retry_state(
        batch_id="test-batch-001",
        attempts=1,
        next_retry_at=past_time,
        last_error="Temporary error"
    )

    assert (
        telemetry_storage.is_retry_due("test-batch-001")
        is True
    )


def test_batch_can_be_moved_to_dead_letter(
    storage_paths, sample_batch
):
    telemetry_storage.enqueue_pending_batch(sample_batch)

    telemetry_storage.update_retry_state(
        batch_id="test-batch-001",
        attempts=3,
        next_retry_at=datetime.now(timezone.utc).isoformat(),
        last_error="HTTP 422"
    )

    telemetry_storage.move_batch_to_dead_letter(
        batch=sample_batch,
        reason="Invalid telemetry payload",
        status_code=422
    )

    pending = telemetry_storage.load_pending_batches()
    dead_letters = telemetry_storage.load_dead_letter_batches()
    retry_state = telemetry_storage.get_retry_state(
        "test-batch-001"
    )

    assert pending == []
    assert len(dead_letters) == 1
    assert dead_letters[0]["batch"]["batch_id"] == "test-batch-001"
    assert dead_letters[0]["status_code"] == 422
    assert retry_state["attempts"] == 0


def test_dead_letter_batch_is_not_duplicated(
    storage_paths, sample_batch
):
    telemetry_storage.move_batch_to_dead_letter(
        batch=sample_batch,
        reason="Invalid payload",
        status_code=422
    )

    telemetry_storage.move_batch_to_dead_letter(
        batch=sample_batch,
        reason="Invalid payload",
        status_code=422
    )

    dead_letters = telemetry_storage.load_dead_letter_batches()

    assert len(dead_letters) == 1
