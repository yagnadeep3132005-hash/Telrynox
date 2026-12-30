
import pytest
from datetime import datetime, timedelta, timezone

from src.telemetry import telemetry_storage as storage


@pytest.fixture
def isolated_storage(tmp_path, monkeypatch):
    """Redirect all storage files to a temporary test directory."""

    monkeypatch.setattr(
        storage, "TELEMETRY_DIR", tmp_path
    )
    monkeypatch.setattr(
        storage, "TELEMETRY_FILE",
        tmp_path / "kubernetes_telemetry.csv"
    )
    monkeypatch.setattr(
        storage, "PENDING_QUEUE_FILE",
        tmp_path / "pending_batches.json"
    )
    monkeypatch.setattr(
        storage, "RETRY_STATE_FILE",
        tmp_path / "retry_state.json"
    )
    monkeypatch.setattr(
        storage, "DEAD_LETTER_FILE",
        tmp_path / "dead_letter_batches.json"
    )

    return tmp_path


def sample_batch(batch_id="test-batch-001"):
    return {
        "batch_id": batch_id,
        "collector_id": "kubernetes-test-collector",
        "records": [
            {"metric_name": "node_ready", "metric_value": 1}
        ]
    }


def test_pending_batch_can_be_enqueued_and_loaded(isolated_storage):
    batch = sample_batch()

    storage.enqueue_pending_batch(batch)

    assert storage.load_pending_batches() == [batch]


def test_duplicate_pending_batch_is_not_added(isolated_storage):
    batch = sample_batch()

    storage.enqueue_pending_batch(batch)
    storage.enqueue_pending_batch(batch)

    assert len(storage.load_pending_batches()) == 1


def test_pending_batch_can_be_removed(isolated_storage):
    batch = sample_batch()

    storage.enqueue_pending_batch(batch)
    storage.remove_pending_batch(batch["batch_id"])

    assert storage.load_pending_batches() == []


def test_retry_state_defaults_for_new_batch(isolated_storage):
    state = storage.get_retry_state("new-batch")

    assert state["attempts"] == 0
    assert state["next_retry_at"] is None
    assert state["last_error"] is None
    assert storage.is_retry_due("new-batch") is True


def test_retry_state_can_be_updated_and_cleared(isolated_storage):
    batch_id = "retry-batch"

    retry_time = (
        datetime.now(timezone.utc) + timedelta(minutes=5)
    ).isoformat()

    storage.update_retry_state(
        batch_id=batch_id,
        attempts=2,
        next_retry_at=retry_time,
        last_error="Temporary API failure"
    )

    state = storage.get_retry_state(batch_id)

    assert state["attempts"] == 2
    assert state["last_error"] == "Temporary API failure"
    assert storage.is_retry_due(batch_id) is False

    storage.clear_retry_state(batch_id)

    assert storage.load_retry_state() == []


def test_negative_retry_attempts_are_rejected(isolated_storage):
    with pytest.raises(ValueError):
        storage.update_retry_state(
            batch_id="invalid-batch",
            attempts=-1,
            next_retry_at=datetime.now(timezone.utc).isoformat(),
            last_error="Invalid attempt count"
        )


def test_invalid_retry_timestamp_is_rejected(isolated_storage):
    with pytest.raises(ValueError):
        storage.update_retry_state(
            batch_id="invalid-batch",
            attempts=1,
            next_retry_at="not-a-timestamp",
            last_error="Invalid timestamp"
        )


def test_due_retry_is_detected(isolated_storage):
    past_time = (
        datetime.now(timezone.utc) - timedelta(minutes=5)
    ).isoformat()

    storage.update_retry_state(
        batch_id="due-batch",
        attempts=1,
        next_retry_at=past_time,
        last_error="Previous failure"
    )

    assert storage.is_retry_due("due-batch") is True


def test_batch_moves_to_dead_letter_queue(isolated_storage):
    batch = sample_batch()

    storage.enqueue_pending_batch(batch)

    storage.update_retry_state(
        batch_id=batch["batch_id"],
        attempts=5,
        next_retry_at=datetime.now(timezone.utc).isoformat(),
        last_error="Repeated API failure"
    )

    storage.move_batch_to_dead_letter(
        batch=batch,
        reason="Maximum retry attempts exceeded",
        status_code=503
    )

    # It must no longer be in the pending queue.
    assert storage.load_pending_batches() == []

    # It must exist in the dead-letter queue.
    dead_letters = storage.load_dead_letter_batches()

    assert len(dead_letters) == 1
    assert dead_letters[0]["batch"] == batch
    assert dead_letters[0]["status_code"] == 503

    # Its retry state must be cleared.
    assert storage.load_retry_state() == []


def test_duplicate_dead_letter_batch_is_not_added(isolated_storage):
    batch = sample_batch()

    storage.enqueue_pending_batch(batch)

    storage.move_batch_to_dead_letter(
        batch=batch,
        reason="Permanent failure",
        status_code=400
    )

    # Repeating the operation should not duplicate the dead letter.
    storage.move_batch_to_dead_letter(
        batch=batch,
        reason="Repeated failure",
        status_code=400
    )

    dead_letters = storage.load_dead_letter_batches()

    assert len(dead_letters) == 1
