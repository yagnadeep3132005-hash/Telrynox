from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from google.cloud import monitoring_v3

from src.telemetry.cloud.gcp_adapter import GCPMonitoringAdapter


class FakeValue:
    def __init__(self, value, value_type="double_value"):
        self.value = value
        self.value_type = value_type

    def WhichOneof(self, field):
        return self.value_type

    @property
    def double_value(self):
        return self.value

    @property
    def int64_value(self):
        return self.value


class FakeTimestamp:
    def ToDatetime(self, tzinfo=None):
        return datetime(2026, 12, 31, 10, 0, tzinfo=tzinfo)


def make_point(value, value_type="double_value"):
    return SimpleNamespace(
        value=FakeValue(value, value_type),
        interval=SimpleNamespace(end_time=FakeTimestamp()),
    )


def make_series(*points):
    return [
        SimpleNamespace(points=list(points))
    ]


def make_client(metric_responses):
    client = Mock()

    def list_time_series(request):
        metric_type = next(
            metric
            for metric in metric_responses
            if f'metric.type = "{metric}"' in request["filter"]
        )
        return metric_responses[metric_type]

    client.list_time_series.side_effect = list_time_series

    return client


def test_collects_all_gcp_vm_metrics():
    metric_responses = {
        GCPMonitoringAdapter.CPU_METRIC: make_series(
            make_point(0.425)
        ),
        "compute.googleapis.com/instance/network/received_bytes_count":
            make_series(make_point(1500, "int64_value")),
        "compute.googleapis.com/instance/network/sent_bytes_count":
            make_series(make_point(2500, "int64_value")),
        "compute.googleapis.com/instance/disk/read_bytes_count":
            make_series(make_point(3500, "int64_value")),
        "compute.googleapis.com/instance/disk/write_bytes_count":
            make_series(make_point(4500, "int64_value")),
    }

    client = make_client(metric_responses)

    adapter = GCPMonitoringAdapter(
        monitoring_client=client,
        project_id="test-project",
        region_name="asia-south1",
    )

    records = adapter.collect_vm_metrics("123456789")

    assert len(records) == 5

    values = {
        record.metric_name: record.metric_value
        for record in records
    }

    assert values["gcp_vm_cpu_utilization"] == pytest.approx(42.5)
    assert values["gcp_vm_network_bytes_received"] == 1500
    assert values["gcp_vm_network_bytes_sent"] == 2500
    assert values["gcp_vm_disk_read_bytes"] == 3500
    assert values["gcp_vm_disk_write_bytes"] == 4500

    assert all(record.source_type == "cloud" for record in records)
    assert all(record.tags["provider"] == "gcp" for record in records)
    assert all(record.tags["region"] == "asia-south1" for record in records)

    assert client.list_time_series.call_count == 5

    calls = client.list_time_series.call_args_list

    cpu_call = calls[0].kwargs["request"]
    cpu_aligner = cpu_call["aggregation"].per_series_aligner

    assert cpu_aligner == (
        monitoring_v3.Aggregation.Aligner.ALIGN_MEAN
    )

    for call in calls[1:]:
        aligner = call.kwargs["request"]["aggregation"].per_series_aligner

        assert aligner == (
            monitoring_v3.Aggregation.Aligner.ALIGN_SUM
        )


def test_ignores_invalid_numeric_values():
    metric_responses = {
        GCPMonitoringAdapter.CPU_METRIC: make_series(
            make_point(float("nan")),
            make_point(-0.5),
        ),
        "compute.googleapis.com/instance/network/received_bytes_count":
            make_series(make_point(float("inf"))),
        "compute.googleapis.com/instance/network/sent_bytes_count":
            make_series(make_point(-100, "int64_value")),
        "compute.googleapis.com/instance/disk/read_bytes_count":
            make_series(make_point(10, "string_value")),
        "compute.googleapis.com/instance/disk/write_bytes_count":
            make_series(make_point(20, "bool_value")),
    }

    adapter = GCPMonitoringAdapter(
        make_client(metric_responses),
        "test-project",
        "asia-south1",
    )

    records = adapter.collect_vm_metrics("123456789")

    assert records == []


def test_returns_empty_list_when_no_metrics_exist():
    metric_responses = {
        GCPMonitoringAdapter.CPU_METRIC: [],
        **{
            metric: []
            for metric in GCPMonitoringAdapter.COUNTER_METRICS
        },
    }

    adapter = GCPMonitoringAdapter(
        make_client(metric_responses),
        "test-project",
        "asia-south1",
    )

    records = adapter.collect_vm_metrics("123456789")

    assert records == []


def test_rejects_missing_monitoring_client():
    with pytest.raises(ValueError, match="Monitoring client is required"):
        GCPMonitoringAdapter(None, "test-project", "asia-south1")


def test_rejects_empty_project_id():
    with pytest.raises(ValueError, match="project ID cannot be empty"):
        GCPMonitoringAdapter(
            Mock(),
            " ",
            "asia-south1",
        )


def test_rejects_empty_region():
    with pytest.raises(ValueError, match="region cannot be empty"):
        GCPMonitoringAdapter(
            Mock(),
            "test-project",
            " ",
        )


def test_rejects_empty_instance_id():
    adapter = GCPMonitoringAdapter(
        Mock(),
        "test-project",
        "asia-south1",
    )

    with pytest.raises(ValueError, match="instance ID cannot be empty"):
        adapter.collect_vm_metrics(" ")


@pytest.mark.parametrize(
    "project_id, region_name",
    [
        (None, "asia-south1"),
        (123, "asia-south1"),
        ("test-project", None),
        ("test-project", 123),
    ],
)
def test_rejects_non_string_project_or_region(project_id, region_name):
    with pytest.raises(ValueError):
        GCPMonitoringAdapter(
            Mock(),
            project_id,
            region_name,
        )


@pytest.mark.parametrize("instance_id", [None, 123, ""])
def test_rejects_invalid_instance_id(instance_id):
    adapter = GCPMonitoringAdapter(
        Mock(),
        "test-project",
        "asia-south1",
    )

    with pytest.raises(ValueError, match="instance ID cannot be empty"):
        adapter.collect_vm_metrics(instance_id)


def test_strips_whitespace_from_identifiers():
    metric_responses = {
        GCPMonitoringAdapter.CPU_METRIC: make_series(
            make_point(0.5)
        ),
        **{
            metric: []
            for metric in GCPMonitoringAdapter.COUNTER_METRICS
        },
    }

    client = make_client(metric_responses)

    adapter = GCPMonitoringAdapter(
        client,
        " test-project ",
        " asia-south1 ",
    )

    records = adapter.collect_vm_metrics(" 123456789 ")

    assert adapter.project_id == "test-project"
    assert adapter.region_name == "asia-south1"
    assert records[0].entity_id == "123456789"

    request = client.list_time_series.call_args_list[0].kwargs["request"]

    assert request["name"] == "projects/test-project"
    assert 'resource.labels.instance_id = "123456789"' in request["filter"]


def test_returns_records_in_chronological_order():
    earlier = datetime(2026, 12, 31, 9, 0, tzinfo=timezone.utc)
    later = datetime(2026, 12, 31, 10, 0, tzinfo=timezone.utc)

    class CustomTimestamp:
        def __init__(self, timestamp):
            self.timestamp = timestamp

        def ToDatetime(self, tzinfo=None):
            return self.timestamp

    earlier_point = SimpleNamespace(
        value=FakeValue(0.3),
        interval=SimpleNamespace(
            end_time=CustomTimestamp(earlier)
        ),
    )

    later_point = SimpleNamespace(
        value=FakeValue(0.5),
        interval=SimpleNamespace(
            end_time=CustomTimestamp(later)
        ),
    )

    metric_responses = {
        GCPMonitoringAdapter.CPU_METRIC: [
            SimpleNamespace(points=[later_point, earlier_point])
        ],
        **{
            metric: []
            for metric in GCPMonitoringAdapter.COUNTER_METRICS
        },
    }

    adapter = GCPMonitoringAdapter(
        make_client(metric_responses),
        "test-project",
        "asia-south1",
    )

    records = adapter.collect_vm_metrics("123456789")

    assert len(records) == 2
    assert records[0].timestamp == earlier
    assert records[1].timestamp == later
