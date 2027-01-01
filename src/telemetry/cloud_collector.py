from src.telemetry.cloud_storage import CloudTelemetryStorage
from src.telemetry import collector_client, telemetry_storage


class CloudCollector:
    """
    Orchestrates AWS, Azure and GCP telemetry collection.

    Provider adapters are injected so collection can be tested
    without live cloud credentials.
    """

    def __init__(
        self,
        collector_id,
        api_url,
        api_key,
        aws_adapter=None,
        azure_adapter=None,
        gcp_adapter=None,
        storage=None,
        delivery=None,
    ):
        if not isinstance(collector_id, str) or not collector_id.strip():
            raise ValueError("Cloud collector ID cannot be empty.")

        if not isinstance(api_url, str) or not api_url.strip():
            raise ValueError("Telrynox API URL cannot be empty.")

        if not isinstance(api_key, str) or not api_key.strip():
            raise ValueError("Cloud collector API key cannot be empty.")

        self.collector_id = collector_id.strip()
        self.api_url = api_url.strip()
        self.api_key = api_key.strip()

        self.aws_adapter = aws_adapter
        self.azure_adapter = azure_adapter
        self.gcp_adapter = gcp_adapter

        self.storage = (
            storage if storage is not None
            else CloudTelemetryStorage()
        )
        self.delivery = delivery or collector_client

        self.headers = {
            "Authorization": f"Bearer {self.api_key}"
        }

    def collect_records(
        self,
        aws_instance_ids=None,
        azure_resource_ids=None,
        gcp_instance_ids=None,
    ):
        """Collect telemetry from all configured provider adapters."""

        records = []

        # AWS EC2
        if aws_instance_ids:
            if self.aws_adapter is None:
                raise RuntimeError(
                    "AWS resources were configured, "
                    "but the AWS adapter was not provided."
                )

            for instance_id in aws_instance_ids:
                records.extend(
                    self.aws_adapter.collect_instance_metrics(
                        instance_id
                    )
                )

        # Azure Virtual Machines
        if azure_resource_ids:
            if self.azure_adapter is None:
                raise RuntimeError(
                    "Azure resources were configured, "
                    "but the Azure adapter was not provided."
                )

            for resource_id in azure_resource_ids:
                records.extend(
                    self.azure_adapter.collect_vm_metrics(
                        resource_id
                    )
                )

        # Google Compute Engine
        if gcp_instance_ids:
            if self.gcp_adapter is None:
                raise RuntimeError(
                    "GCP resources were configured, "
                    "but the GCP adapter was not provided."
                )

            for instance_id in gcp_instance_ids:
                records.extend(
                    self.gcp_adapter.collect_vm_metrics(
                        instance_id
                    )
                )

        return records

    def send_cloud_batch(self, batch):
        """Send one batch using independent cloud storage."""

        return self.delivery.send_batch(
            batch=batch,
            api_url=self.api_url,
            collector_id=self.collector_id,
            headers=self.headers,
            storage=self.storage,
        )

    def transmit_pending_cloud_batches(self):
        """Process only the cloud collector's pending batches."""

        self.delivery.transmit_pending_batches(
            send_function=self.send_cloud_batch,
            storage=self.storage,
        )

    def run_once(
        self,
        aws_instance_ids=None,
        azure_resource_ids=None,
        gcp_instance_ids=None,
    ):
        """
        Perform one collection and delivery cycle.

        Records are persisted before transmission so failed
        deliveries can be retried later.
        """

        # First retry previously queued batches.
        self.transmit_pending_cloud_batches()

        records = self.collect_records(
            aws_instance_ids=aws_instance_ids,
            azure_resource_ids=azure_resource_ids,
            gcp_instance_ids=gcp_instance_ids,
        )

        if not records:
            print("No cloud telemetry records collected.")
            return None

        # Save local backup.
        self.storage.save_telemetry(records)

        # Create a unique batch.
        batch = self.delivery.create_telemetry_batch(
            records=records,
            collector_id=self.collector_id,
        )

        # Persist before attempting delivery.
        self.storage.enqueue_pending_batch(batch)

        # Immediately attempt transmission.
        self.transmit_pending_cloud_batches()

        return batch
