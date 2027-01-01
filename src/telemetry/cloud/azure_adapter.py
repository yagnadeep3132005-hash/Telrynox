
import math
from datetime import datetime, timezone, timedelta

from azure.monitor.querymetrics import MetricAggregationType

from src.telemetry.schemas import TelemetryRecord


class AzureMonitorAdapter:
    """
    Collect Azure Virtual Machine metrics from Azure Monitor.

    The MetricsClient is injected so the adapter can be tested
    without Azure credentials or an actual Azure subscription.
    """

    METRICS = {
        "Percentage CPU": (
            "azure_vm_cpu_utilization",
            "percent",
            "average",
        ),
        "Network In Total": (
            "azure_vm_network_bytes_received",
            "bytes",
            "total",
        ),
        "Network Out Total": (
            "azure_vm_network_bytes_sent",
            "bytes",
            "total",
        ),
        "Disk Read Bytes": (
            "azure_vm_disk_read_bytes",
            "bytes",
            "total",
        ),
        "Disk Write Bytes": (
            "azure_vm_disk_write_bytes",
            "bytes",
            "total",
        ),
    }

    METRIC_NAMESPACE = "Microsoft.Compute/virtualMachines"

    def __init__(self, metrics_client, region_name):

        if metrics_client is None:
            raise ValueError("Azure MetricsClient is required.")

        if not isinstance(region_name, str) or not region_name.strip():
            raise ValueError("Azure region cannot be empty.")

        self.client = metrics_client
        self.region_name = region_name.strip()

    def collect_vm_metrics(self, resource_id):

        if not isinstance(resource_id, str) or not resource_id.strip():
            raise ValueError("Azure resource ID cannot be empty.")

        resource_id = resource_id.strip()

        end_time = datetime.now(timezone.utc)
        start_time = end_time - timedelta(hours=1)

        results = self.client.query_resources(
            resource_ids=[resource_id],
            metric_namespace=self.METRIC_NAMESPACE,
            metric_names=list(self.METRICS.keys()),
            timespan=(start_time, end_time),
            granularity=timedelta(minutes=5),
            aggregations=[
                MetricAggregationType.AVERAGE,
                MetricAggregationType.TOTAL,
            ],
        )

        records = []

        for result in results or []:

            metrics = getattr(result, "metrics", None)

            if not isinstance(metrics, list):
                continue

            for metric in metrics:

                metric_name_from_azure = getattr(
                    metric,
                    "name",
                    None,
                )

                mapping = self.METRICS.get(metric_name_from_azure)

                if mapping is None:
                    continue

                metric_name, unit, aggregation = mapping

                timeseries_list = getattr(
                    metric,
                    "timeseries",
                    None,
                )

                if not isinstance(timeseries_list, list):
                    continue

                for timeseries in timeseries_list:

                    datapoints = getattr(
                        timeseries,
                        "data",
                        None,
                    )

                    if not isinstance(datapoints, list):
                        continue

                    for datapoint in datapoints:

                        value = getattr(
                            datapoint,
                            aggregation,
                            None,
                        )

                        timestamp = getattr(
                            datapoint,
                            "timestamp",
                            None,
                        )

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
                            timestamp = timestamp.astimezone(
                                timezone.utc
                            )

                        records.append(
                            TelemetryRecord(
                                timestamp=timestamp,
                                source_type="cloud",
                                entity_id=resource_id,
                                metric_name=metric_name,
                                metric_value=value,
                                unit=unit,
                                tags={
                                    "provider": "azure",
                                    "service": "virtual_machine",
                                    "region": self.region_name,
                                    "namespace": self.METRIC_NAMESPACE,
                                    "azure_metric": metric_name_from_azure,
                                },
                            )
                        )

        records.sort(key=lambda record: record.timestamp)

        return records
