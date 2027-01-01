
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from src.telemetry.cloud_collector import CloudCollector


def make_record(metric_name):
    return SimpleNamespace(metric_name=metric_name)


@pytest.fixture
def cloud_setup():
    aws = Mock()
    azure = Mock()
    gcp = Mock()

    aws.collect_instance_metrics.return_value = [
        make_record("aws_cpu")
    ]

    azure.collect_vm_metrics.return_value = [
        make_record("azure_cpu")
    ]

    gcp.collect_vm_metrics.return_value = [
        make_record("gcp_cpu")
    ]

    storage = Mock()
    delivery = Mock()

    delivery.create_telemetry_batch.return_value = {
        "batch_id": "test-batch-001",
        "collector_id": "cloud-test-001",
        "records": [],
    }

    collector = CloudCollector(
        collector_id="cloud-test-001",
        api_url="http://localhost:8000/telemetry/batch",
        api_key="test-api-key",
        aws_adapter=aws,
        azure_adapter=azure,
        gcp_adapter=gcp,
        storage=storage,
        delivery=delivery,
    )

    return SimpleNamespace(
        collector=collector,
        aws=aws,
        azure=azure,
        gcp=gcp,
        storage=storage,
        delivery=delivery,
    )


def test_cloud_collector_rejects_empty_collector_id():
    with pytest.raises(ValueError):
        CloudCollector(
            collector_id=" ",
            api_url="http://localhost:8000",
            api_key="test-key",
        )


def test_cloud_collector_rejects_missing_api_key():
    with pytest.raises(ValueError):
        CloudCollector(
            collector_id="cloud-001",
            api_url="http://localhost:8000",
            api_key=" ",
        )


def test_collect_records_from_all_three_providers(cloud_setup):
    setup = cloud_setup

    records = setup.collector.collect_records(
        aws_instance_ids=["i-123"],
        azure_resource_ids=["azure-resource-123"],
        gcp_instance_ids=["gcp-instance-123"],
    )

    assert [record.metric_name for record in records] == [
        "aws_cpu",
        "azure_cpu",
        "gcp_cpu",
    ]

    setup.aws.collect_instance_metrics.assert_called_once_with(
        "i-123"
    )

    setup.azure.collect_vm_metrics.assert_called_once_with(
        "azure-resource-123"
    )

    setup.gcp.collect_vm_metrics.assert_called_once_with(
        "gcp-instance-123"
    )


def test_collect_records_supports_multiple_resources(cloud_setup):
    setup = cloud_setup

    setup.aws.collect_instance_metrics.side_effect = [
        [make_record("aws_cpu_1")],
        [make_record("aws_cpu_2")],
    ]

    records = setup.collector.collect_records(
        aws_instance_ids=["i-123", "i-456"]
    )

    assert len(records) == 2

    assert setup.aws.collect_instance_metrics.call_args_list == [
        call("i-123"),
        call("i-456"),
    ]


def test_missing_aws_adapter_raises_error():
    collector = CloudCollector(
        collector_id="cloud-001",
        api_url="http://localhost:8000",
        api_key="test-key",
    )

    with pytest.raises(RuntimeError, match="AWS adapter"):
        collector.collect_records(
            aws_instance_ids=["i-123"]
        )


def test_send_cloud_batch_uses_shared_delivery(cloud_setup):
    setup = cloud_setup
    batch = {"batch_id": "batch-001"}

    setup.delivery.send_batch.return_value = True

    result = setup.collector.send_cloud_batch(batch)

    assert result is True

    setup.delivery.send_batch.assert_called_once_with(
    batch=batch,
    api_url="http://localhost:8000/telemetry/batch",
    collector_id="cloud-test-001",
    headers={
        "Authorization": "Bearer test-api-key"
    },
    storage=setup.storage,
)


def test_run_once_persists_before_transmission(cloud_setup):
    setup = cloud_setup

    events = []

    setup.storage.save_telemetry.side_effect = (
        lambda records: events.append("save")
    )

    setup.storage.enqueue_pending_batch.side_effect = (
        lambda batch: events.append("enqueue")
    )

    setup.delivery.transmit_pending_batches.side_effect = (
        lambda send_function, storage: events.append("transmit")
    )

    batch = setup.collector.run_once(
        aws_instance_ids=["i-123"]
    )

    assert batch["batch_id"] == "test-batch-001"

    assert events == [
        "transmit",
        "save",
        "enqueue",
        "transmit",
    ]

    setup.storage.save_telemetry.assert_called_once()
    setup.storage.enqueue_pending_batch.assert_called_once_with(
        batch
    )


def test_run_once_returns_none_when_no_records(cloud_setup):
    setup = cloud_setup

    setup.aws.collect_instance_metrics.return_value = []

    result = setup.collector.run_once(
        aws_instance_ids=["i-123"]
    )

    assert result is None

    setup.storage.save_telemetry.assert_not_called()
    setup.storage.enqueue_pending_batch.assert_not_called()

    setup.delivery.create_telemetry_batch.assert_not_called()
