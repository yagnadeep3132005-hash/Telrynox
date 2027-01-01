import json

from src.telemetry.cloud_storage import CloudTelemetryStorage


def test_cloud_storage_uses_independent_directory(tmp_path):
    cloud_storage = CloudTelemetryStorage(
        tmp_path / "cloud"
    )

    other_storage = CloudTelemetryStorage(
        tmp_path / "other"
    )

    cloud_batch = {
        "batch_id": "cloud-001",
        "records": [],
    }

    other_batch = {
        "batch_id": "other-001",
        "records": [],
    }

    cloud_storage.enqueue_pending_batch(cloud_batch)
    other_storage.enqueue_pending_batch(other_batch)

    assert cloud_storage.load_pending_batches() == [
        cloud_batch
    ]

    assert other_storage.load_pending_batches() == [
        other_batch
    ]


def test_cloud_storage_prevents_duplicate_batches(tmp_path):
    storage = CloudTelemetryStorage(tmp_path / "cloud")

    batch = {
        "batch_id": "cloud-001",
        "records": [],
    }

    storage.enqueue_pending_batch(batch)
    storage.enqueue_pending_batch(batch)

    assert len(storage.load_pending_batches()) == 1


def test_cloud_storage_removes_pending_batch(tmp_path):
    storage = CloudTelemetryStorage(tmp_path / "cloud")

    batch = {
        "batch_id": "cloud-001",
        "records": [],
    }

    storage.enqueue_pending_batch(batch)
    storage.remove_pending_batch("cloud-001")

    assert storage.load_pending_batches() == []


def test_cloud_retry_state_is_independent(tmp_path):
    cloud_storage = CloudTelemetryStorage(
        tmp_path / "cloud"
    )

    other_storage = CloudTelemetryStorage(
        tmp_path / "other"
    )

    cloud_storage.update_retry_state(
        batch_id="cloud-001",
        attempts=2,
        next_retry_at="2030-01-01T10:00:00+00:00",
        last_error="Connection timeout",
    )

    cloud_state = cloud_storage.get_retry_state("cloud-001")
    other_state = other_storage.get_retry_state("cloud-001")

    assert cloud_state["attempts"] == 2
    assert cloud_state["last_error"] == "Connection timeout"

    assert other_state["attempts"] == 0
    assert other_state["next_retry_at"] is None


def test_cloud_storage_clears_retry_state(tmp_path):
    storage = CloudTelemetryStorage(tmp_path / "cloud")

    storage.update_retry_state(
        batch_id="cloud-001",
        attempts=1,
        next_retry_at="2030-01-01T10:00:00+00:00",
        last_error="Temporary failure",
    )

    storage.clear_retry_state("cloud-001")

    assert storage.get_retry_state("cloud-001")["attempts"] == 0


def test_cloud_storage_moves_batch_to_dead_letter(tmp_path):
    storage = CloudTelemetryStorage(tmp_path / "cloud")

    batch = {
        "batch_id": "cloud-001",
        "records": [],
    }

    storage.enqueue_pending_batch(batch)

    storage.update_retry_state(
        batch_id="cloud-001",
        attempts=3,
        next_retry_at="2030-01-01T10:00:00+00:00",
        last_error="Server unavailable",
    )

    storage.move_batch_to_dead_letter(
        batch=batch,
        reason="Permanent delivery failure",
        status_code=401,
    )

    dead_letters = storage.load_dead_letter_batches()

    assert len(dead_letters) == 1
    assert dead_letters[0]["batch"] == batch
    assert dead_letters[0]["status_code"] == 401

    assert storage.load_pending_batches() == []
    assert storage.get_retry_state("cloud-001")["attempts"] == 0


def test_cloud_storage_does_not_duplicate_dead_letters(tmp_path):
    storage = CloudTelemetryStorage(tmp_path / "cloud")

    batch = {
        "batch_id": "cloud-001",
        "records": [],
    }

    storage.move_batch_to_dead_letter(
        batch,
        reason="Authentication failed",
        status_code=401,
    )

    storage.move_batch_to_dead_letter(
        batch,
        reason="Authentication failed",
        status_code=401,
    )

    assert len(storage.load_dead_letter_batches()) == 1


def test_cloud_storage_reconciles_orphan_retry_states(tmp_path):
    storage = CloudTelemetryStorage(tmp_path / "cloud")

    storage.update_retry_state(
        batch_id="cloud-001",
        attempts=1,
        next_retry_at="2030-01-01T10:00:00+00:00",
        last_error="Temporary failure",
    )

    storage.update_retry_state(
        batch_id="cloud-002",
        attempts=2,
        next_retry_at="2030-01-01T11:00:00+00:00",
        last_error="Temporary failure",
    )

    removed = storage.reconcile_retry_states(
        {"cloud-001"}
    )

    assert removed == 1

    assert storage.get_retry_state("cloud-001")["attempts"] == 1
    assert storage.get_retry_state("cloud-002")["attempts"] == 0


def test_cloud_storage_persists_batches_to_disk(tmp_path):
    storage_dir = tmp_path / "cloud"

    storage = CloudTelemetryStorage(storage_dir)

    batch = {
        "batch_id": "cloud-001",
        "records": [],
    }

    storage.enqueue_pending_batch(batch)

    # Create a new storage instance pointing to the same directory.
    new_storage = CloudTelemetryStorage(storage_dir)

    assert new_storage.load_pending_batches() == [batch]