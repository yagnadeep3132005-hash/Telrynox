import requests

from src.telemetry import collector_client
from src.telemetry.cloud_storage import CloudTelemetryStorage


def make_batch(batch_id="cloud-001"):
    return {
        "batch_id": batch_id,
        "collector_id": "cloud-collector",
        "records": [
            {"metric_name": "cpu", "metric_value": 75}
        ],
    }


def make_response(status_code):
    response = requests.Response()
    response.status_code = status_code
    response.url = "http://localhost/api/telemetry"
    response.reason = "Test response"
    response._content = b"{}"
    return response


def test_failed_cloud_delivery_saves_retry_in_cloud_storage(
    tmp_path, monkeypatch
):
    cloud_storage = CloudTelemetryStorage(tmp_path / "cloud")
    other_storage = CloudTelemetryStorage(tmp_path / "other")

    batch = make_batch()

    cloud_storage.enqueue_pending_batch(batch)

    def fake_post(*args, **kwargs):
        response = make_response(500)
        return response

    monkeypatch.setattr(
        collector_client.requests,
        "post",
        fake_post,
    )

    successful = collector_client.send_batch(
        batch=batch,
        api_url="http://localhost/api/telemetry",
        collector_id="cloud-collector",
        headers={},
        storage=cloud_storage,
    )

    assert successful is False

    cloud_state = cloud_storage.get_retry_state("cloud-001")

    assert cloud_state["attempts"] == 1
    assert cloud_state["last_error"] is not None

    assert other_storage.get_retry_state("cloud-001")["attempts"] == 0
    assert len(cloud_storage.load_pending_batches()) == 1
    assert other_storage.load_pending_batches() == []


def test_permanent_cloud_delivery_failure_uses_cloud_dead_letter(
    tmp_path, monkeypatch
):
    cloud_storage = CloudTelemetryStorage(tmp_path / "cloud")
    other_storage = CloudTelemetryStorage(tmp_path / "other")

    batch = make_batch()

    cloud_storage.enqueue_pending_batch(batch)

    cloud_storage.update_retry_state(
        batch_id="cloud-001",
        attempts=2,
        next_retry_at="2030-01-01T10:00:00+00:00",
        last_error="Previous failure",
    )

    def fake_post(*args, **kwargs):
        response = make_response(401)
        return response

    monkeypatch.setattr(
        collector_client.requests,
        "post",
        fake_post,
    )

    successful = collector_client.send_batch(
        batch=batch,
        api_url="http://localhost/api/telemetry",
        collector_id="cloud-collector",
        headers={},
        storage=cloud_storage,
    )

    assert successful is False

    dead_letters = cloud_storage.load_dead_letter_batches()

    assert len(dead_letters) == 1
    assert dead_letters[0]["batch"]["batch_id"] == "cloud-001"
    assert dead_letters[0]["status_code"] == 401

    assert cloud_storage.load_pending_batches() == []
    assert cloud_storage.get_retry_state("cloud-001")["attempts"] == 0

    assert other_storage.load_dead_letter_batches() == []
    assert other_storage.load_pending_batches() == []


def test_transmit_pending_batches_processes_only_selected_storage(
    tmp_path,
):
    cloud_storage = CloudTelemetryStorage(tmp_path / "cloud")
    other_storage = CloudTelemetryStorage(tmp_path / "other")

    cloud_batch = make_batch("cloud-001")
    other_batch = make_batch("other-001")

    cloud_storage.enqueue_pending_batch(cloud_batch)
    other_storage.enqueue_pending_batch(other_batch)

    processed_batches = []

    def fake_send(batch):
        processed_batches.append(batch["batch_id"])
        return True

    collector_client.transmit_pending_batches(
        send_function=fake_send,
        storage=cloud_storage,
    )

    assert processed_batches == ["cloud-001"]

    assert cloud_storage.load_pending_batches() == []
    assert other_storage.load_pending_batches() == [other_batch]