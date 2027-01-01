
from datetime import datetime, timedelta, timezone
import math

from google.cloud import monitoring_v3

from src.telemetry.schemas import TelemetryRecord


class GCPMonitoringAdapter:
    """
    Collect Google Compute Engine VM metrics from Cloud Monitoring.

    The Monitoring client is injected so this adapter can be
    tested without GCP credentials or an actual GCP project.
    """

    CPU_METRIC = (
        "compute.googleapis.com/instance/cpu/utilization"
    )

    COUNTER_METRICS = {
        "compute.googleapis.com/instance/network/received_bytes_count": (
            "gcp_vm_network_bytes_received",
            "bytes",
        ),
        "compute.googleapis.com/instance/network/sent_bytes_count": (
            "gcp_vm_network_bytes_sent",
            "bytes",
        ),
        "compute.googleapis.com/instance/disk/read_bytes_count": (
            "gcp_vm_disk_read_bytes",
            "bytes",
        ),
        "compute.googleapis.com/instance/disk/write_bytes_count": (
            "gcp_vm_disk_write_bytes",
            "bytes",
        ),
    }

    def __init__(self, monitoring_client, project_id, region_name):

        if monitoring_client is None:
            raise ValueError("GCP Monitoring client is required.")

        if not isinstance(project_id, str) or not project_id.strip():
            raise ValueError("GCP project ID cannot be empty.")

        if not isinstance(region_name, str) or not region_name.strip():
            raise ValueError("GCP region cannot be empty.")

        self.client = monitoring_client
        self.project_id = project_id.strip()
        self.region_name = region_name.strip()

    def _query_time_series(
        self,
        instance_id,
        metric_type,
        aligner,
        start_time,
        end_time,
    ):

        metric_filter = (
            'resource.type = "gce_instance" '
            f'AND resource.labels.instance_id = "{instance_id}" '
            f'AND metric.type = "{metric_type}"'
        )

        aggregation = monitoring_v3.Aggregation(
            alignment_period={"seconds": 300},
            per_series_aligner=aligner,
        )

        request = {
            "name": f"projects/{self.project_id}",
            "filter": metric_filter,
            "interval": monitoring_v3.TimeInterval(
                start_time=start_time,
                end_time=end_time,
            ),
            "view": (
                monitoring_v3.ListTimeSeriesRequest.TimeSeriesView.FULL
            ),
            "aggregation": aggregation,
        }

        return self.client.list_time_series(request=request)

    @staticmethod
    def _extract_numeric_value(point):

        value = point.value
        value_type = value.WhichOneof("value")

        if value_type not in ("double_value", "int64_value"):
            return None

        numeric_value = getattr(value, value_type)

        if (
            isinstance(numeric_value, bool)
            or not isinstance(numeric_value, (int, float))
            or not math.isfinite(numeric_value)
            or numeric_value < 0
        ):
            return None

        return numeric_value

    @staticmethod
    def _normalise_timestamp(timestamp):

        if not isinstance(timestamp, datetime):
            return None

        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)

        return timestamp.astimezone(timezone.utc)

    def collect_vm_metrics(self, instance_id):

        if not isinstance(instance_id, str) or not instance_id.strip():
            raise ValueError("GCP instance ID cannot be empty.")

        instance_id = instance_id.strip()

        end_time = datetime.now(timezone.utc)
        start_time = end_time - timedelta(hours=1)

        records = []

        # Query 1: CPU utilization uses average aggregation.
        cpu_series = self._query_time_series(
            instance_id=instance_id,
            metric_type=self.CPU_METRIC,
            aligner=monitoring_v3.Aggregation.Aligner.ALIGN_MEAN,
            start_time=start_time,
            end_time=end_time,
        )

        for time_series in cpu_series:

            for point in time_series.points:

                value = self._extract_numeric_value(point)

                if value is None:
                    continue

                timestamp = self._normalise_timestamp(
                    point.interval.end_time.ToDatetime(
                        tzinfo=timezone.utc
                    )
                )

                if timestamp is None:
                    continue

                records.append(
                    TelemetryRecord(
                        timestamp=timestamp,
                        source_type="cloud",
                        entity_id=instance_id,
                        metric_name="gcp_vm_cpu_utilization",
                        metric_value=value * 100,
                        unit="percent",
                        tags={
                            "provider": "gcp",
                            "service": "compute_engine",
                            "region": self.region_name,
                            "metric_type": self.CPU_METRIC,
                        },
                    )
                )

        # Query 2: Network and disk DELTA counters use sum aggregation.
        for metric_type, mapping in self.COUNTER_METRICS.items():

            metric_name, unit = mapping

            counter_series = self._query_time_series(
                instance_id=instance_id,
                metric_type=metric_type,
                aligner=monitoring_v3.Aggregation.Aligner.ALIGN_SUM,
                start_time=start_time,
                end_time=end_time,
            )

            for time_series in counter_series:

                for point in time_series.points:

                    value = self._extract_numeric_value(point)

                    if value is None:
                        continue

                    timestamp = self._normalise_timestamp(
                        point.interval.end_time.ToDatetime(
                            tzinfo=timezone.utc
                        )
                    )

                    if timestamp is None:
                        continue

                    records.append(
                        TelemetryRecord(
                            timestamp=timestamp,
                            source_type="cloud",
                            entity_id=instance_id,
                            metric_name=metric_name,
                            metric_value=value,
                            unit=unit,
                            tags={
                                "provider": "gcp",
                                "service": "compute_engine",
                                "region": self.region_name,
                                "metric_type": metric_type,
                            },
                        )
                    )

        # Ensure consistent chronological ordering.
        records.sort(key=lambda record: record.timestamp)

        return records
