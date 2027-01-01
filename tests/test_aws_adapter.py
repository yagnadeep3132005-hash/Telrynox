
from datetime import datetime, timezone, timedelta

import pytest

from src.telemetry.cloud.aws_adapter import AWSCloudWatchAdapter


TEST_TIMESTAMP = datetime(
    2026, 12, 30, 12, 0, 0,
    tzinfo=timezone.utc,
)


class MockCloudWatchClient:

    def __init__(self):
        self.calls = []

    def get_metric_statistics(self, **kwargs):
        self.calls.append(kwargs)

        metric = kwargs["MetricName"]

        values = {
            "CPUUtilization": 45.5,
            "NetworkIn": 5000,
            "NetworkOut": 3000,
            "DiskReadBytes": 8000,
            "DiskWriteBytes": 4000,
            "EBSReadBytes": 12000,
            "EBSWriteBytes": 9000,
        }

        statistic = kwargs["Statistics"][0]

        return {
            "Datapoints": [
                {
                    statistic: values[metric],
                    "Timestamp": TEST_TIMESTAMP,
                }
            ]
        }


def test_aws_metrics_are_converted_correctly():

    client = MockCloudWatchClient()

    adapter = AWSCloudWatchAdapter(
        cloudwatch_client=client,
        region_name="ap-south-1",
    )

    records = adapter.collect_instance_metrics(
        instance_id="i-test123",
    )

    assert len(records) == 7

    metrics = {
        record.metric_name: record.metric_value
        for record in records
    }

    assert metrics["aws_ec2_cpu_utilization"] == 45.5
    assert metrics["aws_ec2_network_bytes_received"] == 5000
    assert metrics["aws_ec2_network_bytes_sent"] == 3000
    assert metrics["aws_ec2_disk_read_bytes"] == 8000
    assert metrics["aws_ec2_disk_write_bytes"] == 4000
    assert metrics["aws_ec2_ebs_read_bytes"] == 12000
    assert metrics["aws_ec2_ebs_write_bytes"] == 9000

    assert all(
        record.source_type == "cloud"
        for record in records
    )

    assert all(
        record.entity_id == "i-test123"
        for record in records
    )

    assert all(
        record.tags["provider"] == "aws"
        for record in records
    )


def test_correct_cloudwatch_statistics_are_requested():

    client = MockCloudWatchClient()

    adapter = AWSCloudWatchAdapter(
        cloudwatch_client=client,
        region_name="ap-south-1",
    )

    adapter.collect_instance_metrics("i-test123")

    requested_statistics = {
        call["MetricName"]: call["Statistics"][0]
        for call in client.calls
    }

    assert requested_statistics == {
        "CPUUtilization": "Average",
        "NetworkIn": "Sum",
        "NetworkOut": "Sum",
        "DiskReadBytes": "Sum",
        "DiskWriteBytes": "Sum",
        "EBSReadBytes": "Sum",
        "EBSWriteBytes": "Sum",
    }

    assert len(client.calls) == 7


def test_invalid_datapoints_are_ignored():

    class InvalidCloudWatchClient:

        def get_metric_statistics(self, **kwargs):
            statistic = kwargs["Statistics"][0]

            return {
                "Datapoints": [
                    {
                        statistic: float("nan"),
                        "Timestamp": TEST_TIMESTAMP,
                    },
                    {
                        statistic: -10,
                        "Timestamp": TEST_TIMESTAMP,
                    },
                    {
                        statistic: True,
                        "Timestamp": TEST_TIMESTAMP,
                    },
                    {
                        statistic: 50,
                        "Timestamp": "invalid timestamp",
                    },
                ]
            }

    adapter = AWSCloudWatchAdapter(
        cloudwatch_client=InvalidCloudWatchClient(),
        region_name="ap-south-1",
    )

    records = adapter.collect_instance_metrics("i-test123")

    assert records == []


def test_missing_datapoints_return_empty_records():

    class EmptyCloudWatchClient:

        def get_metric_statistics(self, **kwargs):
            return {"Datapoints": []}

    adapter = AWSCloudWatchAdapter(
        cloudwatch_client=EmptyCloudWatchClient(),
        region_name="ap-south-1",
    )

    records = adapter.collect_instance_metrics("i-test123")

    assert records == []


def test_invalid_instance_id_is_rejected():

    adapter = AWSCloudWatchAdapter(
        cloudwatch_client=MockCloudWatchClient(),
        region_name="ap-south-1",
    )

    with pytest.raises(ValueError):
        adapter.collect_instance_metrics("")


def test_invalid_period_is_rejected():

    adapter = AWSCloudWatchAdapter(
        cloudwatch_client=MockCloudWatchClient(),
        region_name="ap-south-1",
    )

    invalid_periods = [0, 30, 90, -60, True, 60.0]

    for period in invalid_periods:
        with pytest.raises(ValueError):
            adapter.collect_instance_metrics(
                "i-test123",
                period_seconds=period,
            )


def test_valid_periods_are_accepted():

    client = MockCloudWatchClient()

    adapter = AWSCloudWatchAdapter(
        cloudwatch_client=client,
        region_name="ap-south-1",
    )

    for period in [60, 300, 600]:
        records = adapter.collect_instance_metrics(
            "i-test123",
            period_seconds=period,
        )

        assert len(records) == 7


def test_records_are_sorted_chronologically():

    class UnsortedCloudWatchClient:

        def get_metric_statistics(self, **kwargs):
            statistic = kwargs["Statistics"][0]

            return {
                "Datapoints": [
                    {
                        statistic: 20,
                        "Timestamp": TEST_TIMESTAMP + timedelta(minutes=5),
                    },
                    {
                        statistic: 10,
                        "Timestamp": TEST_TIMESTAMP,
                    },
                ]
            }

    adapter = AWSCloudWatchAdapter(
        cloudwatch_client=UnsortedCloudWatchClient(),
        region_name="ap-south-1",
    )

    records = adapter.collect_instance_metrics("i-test123")

    timestamps = [record.timestamp for record in records]

    assert timestamps == sorted(timestamps)
    assert len(records) == 14
