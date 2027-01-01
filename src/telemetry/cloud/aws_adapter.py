
import math
from datetime import datetime, timezone, timedelta

from src.telemetry.schemas import TelemetryRecord


class AWSCloudWatchAdapter:
    """
    Collect EC2 infrastructure metrics from AWS CloudWatch.

    The CloudWatch client is injected, allowing tests to use
    mocked clients without AWS credentials.
    """

    METRICS = {
        "CPUUtilization": (
            "aws_ec2_cpu_utilization",
            "percent",
            "Average",
        ),
        "NetworkIn": (
            "aws_ec2_network_bytes_received",
            "bytes",
            "Sum",
        ),
        "NetworkOut": (
            "aws_ec2_network_bytes_sent",
            "bytes",
            "Sum",
        ),
        "DiskReadBytes": (
            "aws_ec2_disk_read_bytes",
            "bytes",
            "Sum",
        ),
        "DiskWriteBytes": (
            "aws_ec2_disk_write_bytes",
            "bytes",
            "Sum",
        ),
        "EBSReadBytes": (
            "aws_ec2_ebs_read_bytes",
            "bytes",
            "Sum",
        ),
        "EBSWriteBytes": (
            "aws_ec2_ebs_write_bytes",
            "bytes",
            "Sum",
        ),
    }

    def __init__(self, cloudwatch_client, region_name):
        if cloudwatch_client is None:
            raise ValueError("CloudWatch client is required.")

        if not isinstance(region_name, str) or not region_name.strip():
            raise ValueError("AWS region cannot be empty.")

        self.cloudwatch = cloudwatch_client
        self.region_name = region_name.strip()

    def collect_instance_metrics(
        self,
        instance_id,
        period_seconds=300,
    ):
        if not isinstance(instance_id, str) or not instance_id.strip():
            raise ValueError("EC2 instance ID cannot be empty.")

        if (
            isinstance(period_seconds, bool)
            or not isinstance(period_seconds, int)
            or period_seconds < 60
            or period_seconds % 60 != 0
        ):
            raise ValueError(
                "Period must be a positive multiple of 60 seconds "
                "and at least 60 seconds."
            )

        instance_id = instance_id.strip()

        end_time = datetime.now(timezone.utc)
        start_time = end_time - timedelta(hours=1)

        records = []

        for cloud_metric, (metric_name, unit, statistic) in self.METRICS.items():

            response = self.cloudwatch.get_metric_statistics(
                Namespace="AWS/EC2",
                MetricName=cloud_metric,
                Dimensions=[
                    {
                        "Name": "InstanceId",
                        "Value": instance_id,
                    }
                ],
                StartTime=start_time,
                EndTime=end_time,
                Period=period_seconds,
                Statistics=[statistic],
            )

            datapoints = response.get("Datapoints", [])

            if not isinstance(datapoints, list):
                continue

            for datapoint in datapoints:

                if not isinstance(datapoint, dict):
                    continue

                value = datapoint.get(statistic)
                timestamp = datapoint.get("Timestamp")

                if (
                    isinstance(value, bool)
                    or not isinstance(value, (int, float))
                    or not math.isfinite(value)
                    or value < 0
                ):
                    continue

                if not isinstance(timestamp, datetime):
                    continue

                if timestamp.tzinfo is None:
                    timestamp = timestamp.replace(
                        tzinfo=timezone.utc
                    )
                else:
                    timestamp = timestamp.astimezone(timezone.utc)

                records.append(
                    TelemetryRecord(
                        timestamp=timestamp,
                        source_type="cloud",
                        entity_id=instance_id,
                        metric_name=metric_name,
                        metric_value=value,
                        unit=unit,
                        tags={
                            "provider": "aws",
                            "service": "ec2",
                            "region": self.region_name,
                            "namespace": "AWS/EC2",
                            "cloud_metric": cloud_metric,
                        },
                    )
                )

        # CloudWatch does not guarantee chronological ordering.
        records.sort(key=lambda record: record.timestamp)

        return records
