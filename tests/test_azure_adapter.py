from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from azure.monitor.querymetrics import MetricAggregationType

from src.telemetry.cloud.azure_adapter import AzureMonitorAdapter


def make_metric(name, average=0.0, total=0.0, timestamp=None):
    if timestamp is None:
        timestamp = datetime.now(timezone.utc)

    datapoint = SimpleNamespace(
        average=average,
        total=total,
        timestamp=timestamp,
    )

    timeseries = SimpleNamespace(data=[datapoint])

    return SimpleNamespace(
        name=name,
        timeseries=[timeseries],
    )


def make_client(metrics):
    client = Mock()
    client.query_resources.return_value = [
        SimpleNamespace(metrics=metrics)
    ]
    return client


def test_collects_azure_vm_metrics_using_correct_aggregations():
    metrics = [
        make_metric("Percentage CPU", average=42.5, total=999),
        make_metric("Network In Total", average=10, total=1500),
        make_metric("Network Out Total", average=20, total=2500),
        make_metric("Disk Read Bytes", average=30, total=3500),
        make_metric("Disk Write Bytes", average=40, total=4500),
    ]

    client = make_client(metrics)
    adapter = AzureMonitorAdapter(client, "centralindia")

    records = adapter.collect_vm_metrics(
        "/subscriptions/test/resourceGroups/test/providers/Microsoft.Compute/virtualMachines/test-vm"
    )

    assert len(records) == 5

    values = {
        record.metric_name: record.metric_value
        for record in records
    }

    assert values["azure_vm_cpu_utilization"] == 42.5
    assert values["azure_vm_network_bytes_received"] == 1500
    assert values["azure_vm_network_bytes_sent"] == 2500
    assert values["azure_vm_disk_read_bytes"] == 3500
    assert values["azure_vm_disk_write_bytes"] == 4500

    assert all(record.source_type == "cloud" for record in records)
    assert all(record.tags["provider"] == "azure" for record in records)
    assert all(record.tags["region"] == "centralindia" for record in records)

    client.query_resources.assert_called_once()

    call_kwargs = client.query_resources.call_args.kwargs

    assert call_kwargs["metric_namespace"] == (
        "Microsoft.Compute/virtualMachines"
    )
    assert call_kwargs["aggregations"] == [
        MetricAggregationType.AVERAGE,
        MetricAggregationType.TOTAL,
    ]


def test_ignores_invalid_metric_values():
    metrics = [
        make_metric("Percentage CPU", average=float("nan")),
        make_metric("Network In Total", total=-10),
        make_metric("Network Out Total", total=float("inf")),
        make_metric("Disk Read Bytes", total=True),
        make_metric("Disk Write Bytes", total="invalid"),
    ]

    adapter = AzureMonitorAdapter(
        make_client(metrics),
        "centralindia",
    )

    records = adapter.collect_vm_metrics("/subscriptions/test/vm")

    assert records == []


def test_ignores_unknown_metrics():
    metrics = [
        make_metric("Unknown Metric", average=10, total=20),
    ]

    adapter = AzureMonitorAdapter(
        make_client(metrics),
        "centralindia",
    )

    records = adapter.collect_vm_metrics("/subscriptions/test/vm")

    assert records == []


def test_ignores_datapoints_without_datetime_timestamp():
    metric = make_metric(
        "Percentage CPU",
        average=25,
        timestamp="not-a-datetime",
    )

    adapter = AzureMonitorAdapter(
        make_client([metric]),
        "centralindia",
    )

    records = adapter.collect_vm_metrics("/subscriptions/test/vm")

    assert records == []


def test_rejects_missing_metrics_client():
    with pytest.raises(ValueError, match="MetricsClient is required"):
        AzureMonitorAdapter(None, "centralindia")


def test_rejects_empty_region():
    with pytest.raises(ValueError, match="region cannot be empty"):
        AzureMonitorAdapter(make_client([]), " ")


def test_rejects_empty_resource_id():
    adapter = AzureMonitorAdapter(
        make_client([]),
        "centralindia",
    )

    with pytest.raises(ValueError, match="resource ID cannot be empty"):
        adapter.collect_vm_metrics(" ")


def test_records_are_sorted_chronologically():
    from datetime import timedelta

    first_timestamp = datetime(
        2026, 12, 30, 12, 0, tzinfo=timezone.utc
    )
    second_timestamp = first_timestamp + timedelta(minutes=5)

    metric = SimpleNamespace(
        name="Percentage CPU",
        timeseries=[
            SimpleNamespace(
                data=[
                    SimpleNamespace(
                        average=50,
                        total=0,
                        timestamp=second_timestamp,
                    ),
                    SimpleNamespace(
                        average=25,
                        total=0,
                        timestamp=first_timestamp,
                    ),
                ]
            )
        ],
    )

    adapter = AzureMonitorAdapter(
        make_client([metric]),
        "centralindia",
    )

    records = adapter.collect_vm_metrics("/subscriptions/test/vm")

    timestamps = [record.timestamp for record in records]

    assert timestamps == sorted(timestamps)
    assert len(records) == 2


def test_naive_timestamps_are_normalized_to_utc():
    naive_timestamp = datetime(2026, 12, 30, 12, 0)

    metric = make_metric(
        "Percentage CPU",
        average=42,
        timestamp=naive_timestamp,
    )

    adapter = AzureMonitorAdapter(
        make_client([metric]),
        "centralindia",
    )

    records = adapter.collect_vm_metrics("/subscriptions/test/vm")

    assert len(records) == 1
    assert records[0].timestamp.tzinfo == timezone.utc


def test_malformed_response_sections_are_ignored():
    client = Mock()
    client.query_resources.return_value = [
        SimpleNamespace(metrics=None),
        SimpleNamespace(),
        SimpleNamespace(metrics=[
            SimpleNamespace(
                name="Percentage CPU",
                timeseries=None,
            )
        ]),
    ]

    adapter = AzureMonitorAdapter(client, "centralindia")

    records = adapter.collect_vm_metrics("/subscriptions/test/vm")

    assert records == []


def test_non_string_resource_id_is_rejected():
    adapter = AzureMonitorAdapter(
        make_client([]),
        "centralindia",
    )

    with pytest.raises(ValueError, match="resource ID cannot be empty"):
        adapter.collect_vm_metrics(None)
