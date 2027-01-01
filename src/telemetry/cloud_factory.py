import os

from dotenv import load_dotenv


def get_required_env(name):
    """Read and validate a required environment variable."""

    value = os.getenv(name)

    if not isinstance(value, str) or not value.strip():
        raise ValueError(
            f"Required environment variable is missing: {name}"
        )

    return value.strip()


def get_optional_env(name, default=None):
    """Read an optional environment variable."""

    value = os.getenv(name)

    if value is None or not value.strip():
        return default

    return value.strip()


def parse_resource_ids(name):
    """
    Parse comma-separated resource identifiers.

    Example:
    id-1,id-2,id-3
    """

    value = get_optional_env(name, "")

    if not value:
        return []

    resource_ids = [
        item.strip()
        for item in value.split(",")
        if item.strip()
    ]

    if not resource_ids:
        return []

    if len(resource_ids) != len(set(resource_ids)):
        raise ValueError(
            f"Duplicate resource identifiers found in {name}."
        )

    return resource_ids


def build_cloud_collector_from_env():
    """
    Build a CloudCollector using environment-based configuration.

    Cloud SDK clients are created only for providers that have
    resource IDs configured.
    """

    load_dotenv()

    # Common Telrynox configuration
    collector_id = get_required_env(
        "TELRYNOX_CLOUD_COLLECTOR_ID"
    )

    api_url = get_required_env("TELRYNOX_API_URL")

    api_key = get_required_env(
        "TELRYNOX_CLOUD_COLLECTOR_API_KEY"
    )

    # Configured cloud resources
    aws_instance_ids = parse_resource_ids(
        "AWS_EC2_INSTANCE_IDS"
    )

    azure_resource_ids = parse_resource_ids(
        "AZURE_VM_RESOURCE_IDS"
    )

    gcp_instance_ids = parse_resource_ids(
        "GCP_VM_INSTANCE_IDS"
    )

    if not any([
        aws_instance_ids,
        azure_resource_ids,
        gcp_instance_ids,
    ]):
        raise ValueError(
            "No cloud resources configured. "
            "Configure at least one AWS, Azure or GCP resource."
        )

    aws_adapter = None
    azure_adapter = None
    gcp_adapter = None

    # ==========================================
    # AWS CLIENT
    # ==========================================

    if aws_instance_ids:
        import boto3

        from src.telemetry.cloud.aws_adapter import (
            AWSCloudWatchAdapter,
        )

        aws_region = get_required_env("AWS_REGION")

        cloudwatch_client = boto3.client(
            "cloudwatch",
            region_name=aws_region,
        )

        aws_adapter = AWSCloudWatchAdapter(
            cloudwatch_client=cloudwatch_client,
            region_name=aws_region,
        )

    # ==========================================
    # AZURE CLIENT
    # ==========================================

    if azure_resource_ids:
        from azure.identity import DefaultAzureCredential
        from azure.monitor.querymetrics import MetricsClient

        from src.telemetry.cloud.azure_adapter import (
            AzureMonitorAdapter,
        )

        azure_region = get_required_env("AZURE_REGION")

        azure_endpoint = get_required_env(
            "AZURE_METRICS_ENDPOINT"
        )

        credential = DefaultAzureCredential()

        metrics_client = MetricsClient(
            endpoint=azure_endpoint,
            credential=credential,
        )

        azure_adapter = AzureMonitorAdapter(
            metrics_client=metrics_client,
            region_name=azure_region,
        )

    # ==========================================
    # GCP CLIENT
    # ==========================================

    if gcp_instance_ids:
        from google.cloud import monitoring_v3

        from src.telemetry.cloud.gcp_adapter import (
            GCPMonitoringAdapter,
        )

        gcp_project_id = get_required_env(
            "GCP_PROJECT_ID"
        )

        gcp_region = get_required_env("GCP_REGION")

        monitoring_client = (
            monitoring_v3.MetricServiceClient()
        )

        gcp_adapter = GCPMonitoringAdapter(
            monitoring_client=monitoring_client,
            project_id=gcp_project_id,
            region_name=gcp_region,
        )

    # ==========================================
    # BUILD CLOUD COLLECTOR
    # ==========================================

    from src.telemetry.cloud_collector import CloudCollector

    collector = CloudCollector(
        collector_id=collector_id,
        api_url=api_url,
        api_key=api_key,
        aws_adapter=aws_adapter,
        azure_adapter=azure_adapter,
        gcp_adapter=gcp_adapter,
    )

    return collector


def run_once_from_env():
    """Build and execute one cloud collection cycle."""

    collector = build_cloud_collector_from_env()

    aws_instance_ids = parse_resource_ids(
        "AWS_EC2_INSTANCE_IDS"
    )

    azure_resource_ids = parse_resource_ids(
        "AZURE_VM_RESOURCE_IDS"
    )

    gcp_instance_ids = parse_resource_ids(
        "GCP_VM_INSTANCE_IDS"
    )

    return collector.run_once(
        aws_instance_ids=aws_instance_ids,
        azure_resource_ids=azure_resource_ids,
        gcp_instance_ids=gcp_instance_ids,
    )
