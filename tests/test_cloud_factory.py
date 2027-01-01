
import pytest

from src.telemetry import cloud_factory


def set_common_env(monkeypatch):
    monkeypatch.setenv(
        "TELRYNOX_CLOUD_COLLECTOR_ID",
        "cloud-test-collector",
    )
    monkeypatch.setenv(
        "TELRYNOX_API_URL",
        "http://localhost:8000/api/telemetry",
    )
    monkeypatch.setenv(
        "TELRYNOX_CLOUD_COLLECTOR_API_KEY",
        "test-cloud-key",
    )


def test_parse_resource_ids():
    monkeypatch_values = "i-001, i-002, i-003"

    import os

    os.environ["TEST_RESOURCE_IDS"] = monkeypatch_values

    try:
        result = cloud_factory.parse_resource_ids(
            "TEST_RESOURCE_IDS"
        )

        assert result == ["i-001", "i-002", "i-003"]
    finally:
        os.environ.pop("TEST_RESOURCE_IDS", None)


def test_parse_resource_ids_rejects_duplicates(monkeypatch):
    monkeypatch.setenv(
        "TEST_RESOURCE_IDS",
        "i-001,i-002,i-001",
    )

    with pytest.raises(ValueError, match="Duplicate"):
        cloud_factory.parse_resource_ids("TEST_RESOURCE_IDS")


def test_factory_rejects_missing_required_environment_variable(
    monkeypatch,
):
    monkeypatch.delenv(
        "TELRYNOX_CLOUD_COLLECTOR_ID",
        raising=False,
    )

    with pytest.raises(ValueError, match="TELRYNOX_CLOUD_COLLECTOR_ID"):
        cloud_factory.get_required_env(
            "TELRYNOX_CLOUD_COLLECTOR_ID"
        )


def test_factory_rejects_configuration_without_resources(
    monkeypatch,
):
    set_common_env(monkeypatch)

    monkeypatch.delenv("AWS_EC2_INSTANCE_IDS", raising=False)
    monkeypatch.delenv("AZURE_VM_RESOURCE_IDS", raising=False)
    monkeypatch.delenv("GCP_VM_INSTANCE_IDS", raising=False)

    with pytest.raises(ValueError, match="No cloud resources"):
        cloud_factory.build_cloud_collector_from_env()


def test_factory_builds_aws_adapter(monkeypatch):
    import boto3

    set_common_env(monkeypatch)

    monkeypatch.setenv("AWS_REGION", "ap-south-1")
    monkeypatch.setenv("AWS_EC2_INSTANCE_IDS", "i-123456789")

    monkeypatch.delenv("AZURE_VM_RESOURCE_IDS", raising=False)
    monkeypatch.delenv("GCP_VM_INSTANCE_IDS", raising=False)

    fake_cloudwatch_client = object()
    calls = []

    def fake_boto3_client(service_name, region_name):
        calls.append((service_name, region_name))
        return fake_cloudwatch_client

    monkeypatch.setattr(
        boto3,
        "client",
        fake_boto3_client,
    )

    collector = cloud_factory.build_cloud_collector_from_env()

    assert calls == [("cloudwatch", "ap-south-1")]

    assert collector.aws_adapter is not None
    assert collector.azure_adapter is None
    assert collector.gcp_adapter is None

    assert collector.aws_adapter.cloudwatch is fake_cloudwatch_client
    assert collector.aws_adapter.region_name == "ap-south-1"

    assert collector.collector_id == "cloud-test-collector"


def test_factory_requires_azure_endpoint_when_azure_is_configured(
    monkeypatch,
):
    set_common_env(monkeypatch)

    monkeypatch.setenv(
        "AZURE_VM_RESOURCE_IDS",
        "/subscriptions/test/resourceGroups/test/providers/Microsoft.Compute/virtualMachines/vm1",
    )

    monkeypatch.setenv("AZURE_REGION", "eastus")

    monkeypatch.delenv(
        "AZURE_METRICS_ENDPOINT",
        raising=False,
    )

    monkeypatch.delenv("AWS_EC2_INSTANCE_IDS", raising=False)
    monkeypatch.delenv("GCP_VM_INSTANCE_IDS", raising=False)

    with pytest.raises(
        ValueError,
        match="AZURE_METRICS_ENDPOINT",
    ):
        cloud_factory.build_cloud_collector_from_env()


def test_factory_builds_azure_adapter(monkeypatch):
    import azure.identity
    import azure.monitor.querymetrics

    set_common_env(monkeypatch)

    resource_id = (
        "/subscriptions/test/resourceGroups/test/"
        "providers/Microsoft.Compute/virtualMachines/vm1"
    )

    monkeypatch.setenv("AZURE_REGION", "eastus")
    monkeypatch.setenv(
        "AZURE_METRICS_ENDPOINT",
        "https://eastus.metrics.monitor.azure.com",
    )
    monkeypatch.setenv("AZURE_VM_RESOURCE_IDS", resource_id)

    monkeypatch.delenv("AWS_EC2_INSTANCE_IDS", raising=False)
    monkeypatch.delenv("GCP_VM_INSTANCE_IDS", raising=False)

    fake_credential = object()
    fake_metrics_client = object()
    calls = {}

    def fake_credential_builder():
        calls["credential"] = True
        return fake_credential

    def fake_metrics_client_builder(endpoint, credential):
        calls["endpoint"] = endpoint
        calls["credential_passed"] = credential
        return fake_metrics_client

    monkeypatch.setattr(
        azure.identity,
        "DefaultAzureCredential",
        fake_credential_builder,
    )

    monkeypatch.setattr(
        azure.monitor.querymetrics,
        "MetricsClient",
        fake_metrics_client_builder,
    )

    collector = cloud_factory.build_cloud_collector_from_env()

    assert calls["credential"] is True

    assert calls["endpoint"] == (
        "https://eastus.metrics.monitor.azure.com"
    )

    assert calls["credential_passed"] is fake_credential

    assert collector.azure_adapter is not None
    assert collector.aws_adapter is None
    assert collector.gcp_adapter is None

    assert collector.azure_adapter.client is fake_metrics_client
    assert collector.azure_adapter.region_name == "eastus"


def test_factory_builds_gcp_adapter(monkeypatch):
    from google.cloud import monitoring_v3

    set_common_env(monkeypatch)

    monkeypatch.setenv("GCP_PROJECT_ID", "telrynox-test-project")
    monkeypatch.setenv("GCP_REGION", "asia-south1")
    monkeypatch.setenv("GCP_VM_INSTANCE_IDS", "123456789")

    monkeypatch.delenv("AWS_EC2_INSTANCE_IDS", raising=False)
    monkeypatch.delenv("AZURE_VM_RESOURCE_IDS", raising=False)

    fake_monitoring_client = object()
    calls = []

    def fake_monitoring_client_builder():
        calls.append("created")
        return fake_monitoring_client

    monkeypatch.setattr(
        monitoring_v3,
        "MetricServiceClient",
        fake_monitoring_client_builder,
    )

    collector = cloud_factory.build_cloud_collector_from_env()

    assert calls == ["created"]

    assert collector.gcp_adapter is not None
    assert collector.aws_adapter is None
    assert collector.azure_adapter is None

    assert collector.gcp_adapter.client is fake_monitoring_client
    assert (
        collector.gcp_adapter.project_id
        == "telrynox-test-project"
    )
    assert collector.gcp_adapter.region_name == "asia-south1"


def test_run_once_from_env_passes_configured_resources(monkeypatch):
    set_common_env(monkeypatch)

    monkeypatch.setenv("AWS_EC2_INSTANCE_IDS", "i-001, i-002")
    monkeypatch.setenv("AZURE_VM_RESOURCE_IDS", "/azure/vm-001")
    monkeypatch.setenv("GCP_VM_INSTANCE_IDS", "123456789")

    expected_result = {"batch_id": "test-cloud-batch"}
    captured = {}

    class FakeCollector:
        def run_once(self, **kwargs):
            captured.update(kwargs)
            return expected_result

    monkeypatch.setattr(
        cloud_factory,
        "build_cloud_collector_from_env",
        lambda: FakeCollector(),
    )

    result = cloud_factory.run_once_from_env()

    assert result == expected_result

    assert captured == {
        "aws_instance_ids": ["i-001", "i-002"],
        "azure_resource_ids": ["/azure/vm-001"],
        "gcp_instance_ids": ["123456789"],
    }
