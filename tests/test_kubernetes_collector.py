
from datetime import datetime, timezone
from types import SimpleNamespace
import pytest
from src.telemetry.kubernetes_collector import (
    create_record,
    collect_node_metrics,
    collect_pod_metrics,
    collect_deployment_metrics,
    collect_kubernetes_telemetry,
)
from src.telemetry import kubernetes_collector

TEST_TIMESTAMP = datetime(
    2026, 12, 30, 12, 0, 0,
    tzinfo=timezone.utc
)


def make_condition(condition_type, status):
    return SimpleNamespace(
        type=condition_type,
        status=status
    )


def make_node():
    return SimpleNamespace(
        metadata=SimpleNamespace(
            name="test-node",
            uid="node-uid-001"
        ),
        status=SimpleNamespace(
            conditions=[
                make_condition("Ready", "True"),
                make_condition("MemoryPressure", "False"),
                make_condition("DiskPressure", "False"),
                make_condition("PIDPressure", "False"),
            ],
            capacity={
                "cpu": "4",
                "memory": "8Gi"
            },
            allocatable={
                "cpu": "3500m",
                "memory": "7Gi"
            }
        )
    )


def make_pod():
    return SimpleNamespace(
        metadata=SimpleNamespace(
            name="test-pod",
            namespace="default",
            uid="pod-uid-001"
        ),
        spec=SimpleNamespace(
            node_name="test-node"
        ),
        status=SimpleNamespace(
            phase="Running",
            conditions=[
                make_condition("Ready", "True")
            ],
            container_statuses=[
                SimpleNamespace(
                    restart_count=2,
                    state=SimpleNamespace(
                        running=SimpleNamespace()
                    )
                ),
                SimpleNamespace(
                    restart_count=1,
                    state=SimpleNamespace(
                        running=SimpleNamespace()
                    )
                )
            ]
        )
    )


def make_deployment():
    return SimpleNamespace(
        metadata=SimpleNamespace(
            name="test-deployment",
            namespace="default",
            uid="deployment-uid-001"
        ),
        spec=SimpleNamespace(
            replicas=3
        ),
        status=SimpleNamespace(
            ready_replicas=2,
            available_replicas=2,
            unavailable_replicas=1
        )
    )


def test_create_record_uses_common_schema():

    record = create_record(
        TEST_TIMESTAMP,
        "node:test-node",
        "test-node",
        "test_metric",
        1,
        "boolean",
        "node",
        node_name="test-node"
    )

    assert record.source_type == "container"
    assert record.entity_id == "node:test-node"
    assert record.metric_value == 1
    assert record.tags["platform"] == "kubernetes"
    assert record.tags["resource_type"] == "node"


def test_node_metrics_are_collected():

    core_api = SimpleNamespace(
        list_node=lambda: SimpleNamespace(
            items=[make_node()]
        )
    )

    records = collect_node_metrics(
        core_api,
        TEST_TIMESTAMP
    )

    assert len(records) == 8

    metrics = {
        record.metric_name: record.metric_value
        for record in records
    }

    assert metrics["kubernetes_node_ready"] == 1
    assert metrics["kubernetes_node_memory_pressure"] == 0
    assert metrics["kubernetes_node_cpu_capacity"] == 4
    assert metrics["kubernetes_node_cpu_allocatable"] == 3.5
    assert records[0].entity_id == "node:node-uid-001"


def test_pod_metrics_are_collected():

    core_api = SimpleNamespace(
        list_pod_for_all_namespaces=lambda: SimpleNamespace(
            items=[make_pod()]
        )
    )

    records = collect_pod_metrics(
        core_api,
        TEST_TIMESTAMP
    )

    assert len(records) == 5

    metrics = {
        record.metric_name: record.metric_value
        for record in records
    }

    assert metrics["kubernetes_pod_running"] == 1
    assert metrics["kubernetes_pod_ready"] == 1
    assert metrics["kubernetes_pod_scheduled"] == 1
    assert metrics["kubernetes_pod_restart_count"] == 3
    assert metrics["kubernetes_pod_running_containers"] == 2
    assert records[0].entity_id == "pod:default:pod-uid-001"


def test_deployment_metrics_are_collected():

    apps_api = SimpleNamespace(
        list_deployment_for_all_namespaces=lambda: SimpleNamespace(
            items=[make_deployment()]
        )
    )

    records = collect_deployment_metrics(
        apps_api,
        TEST_TIMESTAMP
    )

    assert len(records) == 4

    metrics = {
        record.metric_name: record.metric_value
        for record in records
    }

    assert metrics["kubernetes_deployment_desired_replicas"] == 3
    assert metrics["kubernetes_deployment_ready_replicas"] == 2
    assert metrics["kubernetes_deployment_available_replicas"] == 2
    assert metrics["kubernetes_deployment_unavailable_replicas"] == 1
    assert records[0].entity_id == "deployment:default:deployment-uid-001"


from kubernetes.client.exceptions import ApiException


def test_node_with_missing_conditions_and_resources():

    node = SimpleNamespace(
        metadata=SimpleNamespace(
            name="minimal-node"
        ),
        status=SimpleNamespace(
            conditions=None,
            capacity=None,
            allocatable=None
        )
    )

    core_api = SimpleNamespace(
        list_node=lambda: SimpleNamespace(
            items=[node]
        )
    )

    records = collect_node_metrics(
        core_api,
        TEST_TIMESTAMP
    )

    assert len(records) == 4

    metrics = {
        record.metric_name: record.metric_value
        for record in records
    }

    assert metrics["kubernetes_node_ready"] == 0
    assert metrics["kubernetes_node_memory_pressure"] == 0
    assert metrics["kubernetes_node_disk_pressure"] == 0
    assert metrics["kubernetes_node_pid_pressure"] == 0


def test_pending_pod_without_container_statuses():

    pod = SimpleNamespace(
        metadata=SimpleNamespace(
            name="pending-pod",
            namespace="default"
        ),
        spec=SimpleNamespace(
            node_name=None
        ),
        status=SimpleNamespace(
            phase="Pending",
            conditions=[],
            container_statuses=None
        )
    )

    core_api = SimpleNamespace(
        list_pod_for_all_namespaces=lambda: SimpleNamespace(
            items=[pod]
        )
    )

    records = collect_pod_metrics(
        core_api,
        TEST_TIMESTAMP
    )

    metrics = {
        record.metric_name: record.metric_value
        for record in records
    }

    assert len(records) == 5
    assert metrics["kubernetes_pod_running"] == 0
    assert metrics["kubernetes_pod_ready"] == 0
    assert metrics["kubernetes_pod_scheduled"] == 0
    assert metrics["kubernetes_pod_restart_count"] == 0
    assert metrics["kubernetes_pod_running_containers"] == 0


def test_deployment_with_zero_replicas():

    deployment = SimpleNamespace(
        metadata=SimpleNamespace(
            name="zero-deployment",
            namespace="default"
        ),
        spec=SimpleNamespace(
            replicas=0
        ),
        status=SimpleNamespace(
            ready_replicas=None,
            available_replicas=None,
            unavailable_replicas=None
        )
    )

    apps_api = SimpleNamespace(
        list_deployment_for_all_namespaces=lambda: SimpleNamespace(
            items=[deployment]
        )
    )

    records = collect_deployment_metrics(
        apps_api,
        TEST_TIMESTAMP
    )

    assert len(records) == 4

    assert all(
        record.metric_value == 0
        for record in records
    )


def test_empty_cluster_returns_no_records():

    core_api = SimpleNamespace(
        list_node=lambda: SimpleNamespace(items=[]),
        list_pod_for_all_namespaces=lambda: SimpleNamespace(items=[])
    )

    apps_api = SimpleNamespace(
        list_deployment_for_all_namespaces=lambda: SimpleNamespace(items=[])
    )

    records = collect_kubernetes_telemetry(
        core_api,
        apps_api
    )

    assert records == []


def test_kubernetes_api_error_is_propagated():

    def raise_api_error():
        raise ApiException(
            status=500,
            reason="Test API failure"
        )

    core_api = SimpleNamespace(
        list_node=raise_api_error
    )

    try:
        collect_node_metrics(
            core_api,
            TEST_TIMESTAMP
        )
        assert False, "Expected Kubernetes API exception"

    except ApiException as error:
        assert error.status == 500

def test_missing_api_key_stops_collector(monkeypatch):
    monkeypatch.setattr(
        kubernetes_collector,
        "API_KEY",
        ""
    )

    with pytest.raises(RuntimeError):
        kubernetes_collector.run_collector()


def test_empty_collector_id_stops_collector(monkeypatch):
    monkeypatch.setattr(
        kubernetes_collector,
        "API_KEY",
        "test-api-key"
    )

    monkeypatch.setattr(
        kubernetes_collector,
        "COLLECTOR_ID",
        "   "
    )

    with pytest.raises(RuntimeError):
        kubernetes_collector.run_collector()


def test_invalid_collection_interval_is_rejected(monkeypatch):
    monkeypatch.setattr(
        kubernetes_collector,
        "API_KEY",
        "test-api-key"
    )

    with pytest.raises(ValueError):
        kubernetes_collector.run_collector(
            collection_interval=0
        )


def test_negative_collection_interval_is_rejected(monkeypatch):
    monkeypatch.setattr(
        kubernetes_collector,
        "API_KEY",
        "test-api-key"
    )

    with pytest.raises(ValueError):
        kubernetes_collector.run_collector(
            collection_interval=-5
        )


def test_kubernetes_clients_close_after_collector_stops(monkeypatch):

    closed_clients = []

    class MockApiClient:

        def close(self):
            closed_clients.append(True)

    class MockCoreApi:

        api_client = MockApiClient()

        def list_node(self):
            return None

    class MockAppsApi:

        api_client = MockApiClient()

    monkeypatch.setattr(
        kubernetes_collector,
        "API_KEY",
        "test-api-key"
    )

    monkeypatch.setattr(
        kubernetes_collector.config,
        "load_kube_config",
        lambda: None
    )

    monkeypatch.setattr(
        kubernetes_collector.client,
        "CoreV1Api",
        MockCoreApi
    )

    monkeypatch.setattr(
        kubernetes_collector.client,
        "AppsV1Api",
        MockAppsApi
    )

    monkeypatch.setattr(
        kubernetes_collector,
        "transmit_pending_kubernetes_batches",
        lambda: None
    )

    monkeypatch.setattr(
        kubernetes_collector,
        "collect_kubernetes_telemetry",
        lambda core_api, apps_api: []
    )

    def stop_collector(interval):
        raise KeyboardInterrupt

    monkeypatch.setattr(
        kubernetes_collector.time,
        "sleep",
        stop_collector
    )

    kubernetes_collector.run_collector()

    assert len(closed_clients) == 2


def test_kubernetes_clients_close_after_startup_failure(monkeypatch):

    closed_clients = []

    class MockApiClient:

        def close(self):
            closed_clients.append(True)

    class MockCoreApi:

        api_client = MockApiClient()

        def list_node(self):
            raise kubernetes_collector.ApiException(
                status=500,
                reason="Test connection failure"
            )

    class MockAppsApi:

        api_client = MockApiClient()

    monkeypatch.setattr(
        kubernetes_collector,
        "API_KEY",
        "test-api-key"
    )

    monkeypatch.setattr(
        kubernetes_collector.config,
        "load_kube_config",
        lambda: None
    )

    monkeypatch.setattr(
        kubernetes_collector.client,
        "CoreV1Api",
        MockCoreApi
    )

    monkeypatch.setattr(
        kubernetes_collector.client,
        "AppsV1Api",
        MockAppsApi
    )

    with pytest.raises(RuntimeError):
        kubernetes_collector.run_collector()

    assert len(closed_clients) == 2

def test_kubernetes_clients_close_after_runtime_failure(monkeypatch):

    closed_clients = []

    class MockApiClient:

        def close(self):
            closed_clients.append(True)

    class MockCoreApi:

        api_client = MockApiClient()

        def list_node(self):
            return None

    class MockAppsApi:

        api_client = MockApiClient()

    monkeypatch.setattr(
        kubernetes_collector,
        "API_KEY",
        "test-api-key"
    )

    monkeypatch.setattr(
        kubernetes_collector.config,
        "load_kube_config",
        lambda: None
    )

    monkeypatch.setattr(
        kubernetes_collector.client,
        "CoreV1Api",
        MockCoreApi
    )

    monkeypatch.setattr(
        kubernetes_collector.client,
        "AppsV1Api",
        MockAppsApi
    )

    def raise_runtime_error():
        raise RuntimeError("Unexpected transmission failure")

    monkeypatch.setattr(
        kubernetes_collector,
        "transmit_pending_kubernetes_batches",
        raise_runtime_error
    )

    with pytest.raises(
        RuntimeError,
        match="Unexpected transmission failure"
    ):
        kubernetes_collector.run_collector()

    assert len(closed_clients) == 2
