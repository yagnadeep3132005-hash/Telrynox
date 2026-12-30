
import os
import sys
import time
import socket

from pathlib import Path
from datetime import datetime, timezone

from dotenv import load_dotenv
from kubernetes import client, config
from kubernetes.client.exceptions import ApiException
from kubernetes.utils.quantity import parse_quantity


# ==========================================
# PROJECT CONFIGURATION
# ==========================================

PROJECT_ROOT = Path(__file__).resolve().parents[2]

sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv(PROJECT_ROOT / ".env")


# ==========================================
# KUBERNETES-SPECIFIC STORAGE
# ==========================================

KUBERNETES_TELEMETRY_DIR = (
    PROJECT_ROOT / "data" / "telemetry_kubernetes"
)

KUBERNETES_TELEMETRY_DIR.mkdir(
    parents=True,
    exist_ok=True
)

# Configure before importing shared storage.
os.environ["TELRYNOX_TELEMETRY_DIR"] = str(
    KUBERNETES_TELEMETRY_DIR
)

os.environ["TELRYNOX_TELEMETRY_FILENAME"] = (
    "kubernetes_telemetry.csv"
)


# ==========================================
# COLLECTOR CONFIGURATION
# ==========================================

API_URL = os.getenv(
    "TELRYNOX_API_URL",
    "http://127.0.0.1:8000/telemetry/batch"
)

COLLECTOR_ID = os.getenv(
    "TELRYNOX_KUBERNETES_COLLECTOR_ID",
    "kubernetes-monitor-collector-001"
)

API_KEY = os.getenv(
    "TELRYNOX_KUBERNETES_COLLECTOR_API_KEY"
)

HEADERS = {
    "Authorization": f"Bearer {API_KEY}"
}


# ==========================================
# SHARED TELEMETRY COMPONENTS
# ==========================================

from src.telemetry.schemas import TelemetryRecord
from src.telemetry import collector_client
from src.telemetry import telemetry_storage


# ==========================================
# CREATE COMMON TELEMETRY RECORD
# ==========================================

def create_record(
    timestamp,
    entity_id,
    hostname,
    metric_name,
    metric_value,
    unit,
    resource_type,
    **metadata
):

    tags = {
        "platform": "kubernetes",
        "resource_type": resource_type
    }

    tags.update({
        key: str(value)
        for key, value in metadata.items()
        if value is not None
    })

    return TelemetryRecord(
        timestamp=timestamp,
        source_type="container",
        entity_id=entity_id,
        metric_name=metric_name,
        metric_value=float(metric_value),
        unit=unit,
        hostname=hostname,
        tags=tags
    )


# ==========================================
# NODE TELEMETRY
# ==========================================

def collect_node_metrics(core_api, timestamp):

    records = []

    nodes = core_api.list_node().items

    for node in nodes:

        node_name = node.metadata.name

        conditions = {
            condition.type: condition.status
            for condition in (node.status.conditions or [])
        }

        ready = conditions.get("Ready") == "True"

        hostname = node_name

        node_uid = getattr(node.metadata, "uid", None)
        node_id = f"node:{node_uid}" if node_uid else f"node:{node_name}"

        records.extend([

            create_record(
                timestamp,
                node_id,
                hostname,
                "kubernetes_node_ready",
                int(ready),
                "boolean",
                "node",
                node_name=node_name
            ),

            create_record(
                timestamp,
                node_id,
                hostname,
                "kubernetes_node_memory_pressure",
                int(conditions.get("MemoryPressure") == "True"),
                "boolean",
                "node",
                node_name=node_name
            ),

            create_record(
                timestamp,
                node_id,
                hostname,
                "kubernetes_node_disk_pressure",
                int(conditions.get("DiskPressure") == "True"),
                "boolean",
                "node",
                node_name=node_name
            ),

            create_record(
                timestamp,
                node_id,
                hostname,
                "kubernetes_node_pid_pressure",
                int(conditions.get("PIDPressure") == "True"),
                "boolean",
                "node",
                node_name=node_name
            )

        ])

        capacity = node.status.capacity or {}
        allocatable = node.status.allocatable or {}

        for resource in ("cpu", "memory"):

            if resource in capacity:

                records.append(
                    create_record(
                        timestamp,
                        node_id,
                        hostname,
                        f"kubernetes_node_{resource}_capacity",
                        parse_quantity(capacity[resource]),
                        "cores" if resource == "cpu" else "bytes",
                        "node",
                        node_name=node_name
                    )
                )

            if resource in allocatable:

                records.append(
                    create_record(
                        timestamp,
                        node_id,
                        hostname,
                        f"kubernetes_node_{resource}_allocatable",
                        parse_quantity(allocatable[resource]),
                        "cores" if resource == "cpu" else "bytes",
                        "node",
                        node_name=node_name
                    )
                )

    return records


# ==========================================
# POD TELEMETRY
# ==========================================

def collect_pod_metrics(core_api, timestamp):

    records = []

    pods = core_api.list_pod_for_all_namespaces().items

    for pod in pods:

        namespace = pod.metadata.namespace
        pod_name = pod.metadata.name
        node_name = pod.spec.node_name

        pod_uid = getattr(pod.metadata, "uid", None)
        entity_id = (
            f"pod:{namespace}:{pod_uid}"
            if pod_uid
            else f"pod:{namespace}:{pod_name}"
        )

        phase = pod.status.phase or "Unknown"

        conditions = pod.status.conditions or []

        ready = any(
            condition.type == "Ready"
            and condition.status == "True"
            for condition in conditions
        )

        scheduled = node_name is not None

        container_statuses = (
            pod.status.container_statuses or []
        )

        restart_count = sum(
            status.restart_count
            for status in container_statuses
        )

        running_containers = sum(
            1 for status in container_statuses
            if status.state and status.state.running
        )

        records.extend([

            create_record(
                timestamp,
                entity_id,
                node_name,
                "kubernetes_pod_running",
                int(phase == "Running"),
                "boolean",
                "pod",
                namespace=namespace,
                pod_name=pod_name,
                node_name=node_name,
                phase=phase
            ),

            create_record(
                timestamp,
                entity_id,
                node_name,
                "kubernetes_pod_ready",
                int(ready),
                "boolean",
                "pod",
                namespace=namespace,
                pod_name=pod_name,
                node_name=node_name,
                phase=phase
            ),

            create_record(
                timestamp,
                entity_id,
                node_name,
                "kubernetes_pod_scheduled",
                int(scheduled),
                "boolean",
                "pod",
                namespace=namespace,
                pod_name=pod_name
            ),

            create_record(
                timestamp,
                entity_id,
                node_name,
                "kubernetes_pod_restart_count",
                restart_count,
                "count",
                "pod",
                namespace=namespace,
                pod_name=pod_name
            ),

            create_record(
                timestamp,
                entity_id,
                node_name,
                "kubernetes_pod_running_containers",
                running_containers,
                "count",
                "pod",
                namespace=namespace,
                pod_name=pod_name
            )

        ])

    return records


# ==========================================
# DEPLOYMENT TELEMETRY
# ==========================================

def collect_deployment_metrics(apps_api, timestamp):

    records = []

    deployments = (
        apps_api.list_deployment_for_all_namespaces().items
    )

    for deployment in deployments:

        namespace = deployment.metadata.namespace
        name = deployment.metadata.name

        deployment_uid = getattr(deployment.metadata, "uid", None)
        entity_id = (
            f"deployment:{namespace}:{deployment_uid}"
            if deployment_uid
            else f"deployment:{namespace}:{name}"
        )

        spec = deployment.spec
        status = deployment.status

        desired = spec.replicas or 0
        ready = status.ready_replicas or 0
        available = status.available_replicas or 0
        unavailable = status.unavailable_replicas or 0

        values = {
            "desired_replicas": desired,
            "ready_replicas": ready,
            "available_replicas": available,
            "unavailable_replicas": unavailable
        }

        for metric_name, value in values.items():

            records.append(
                create_record(
                    timestamp,
                    entity_id,
                    None,
                    f"kubernetes_deployment_{metric_name}",
                    value,
                    "count",
                    "deployment",
                    namespace=namespace,
                    deployment_name=name
                )
            )

    return records


# ==========================================
# COLLECT ALL KUBERNETES TELEMETRY
# ==========================================

def collect_kubernetes_telemetry(
    core_api,
    apps_api
):

    timestamp = datetime.now(timezone.utc)

    records = []

    records.extend(
        collect_node_metrics(
            core_api,
            timestamp
        )
    )

    records.extend(
        collect_pod_metrics(
            core_api,
            timestamp
        )
    )

    records.extend(
        collect_deployment_metrics(
            apps_api,
            timestamp
        )
    )

    return records


# ==========================================
# SEND KUBERNETES BATCH
# ==========================================

def send_kubernetes_batch(batch):

    return collector_client.send_batch(
        batch=batch,
        api_url=API_URL,
        collector_id=COLLECTOR_ID,
        headers=HEADERS
    )

def close_kubernetes_clients(core_api=None, apps_api=None):
    """Close initialized Kubernetes API clients safely."""

    for api in (apps_api, core_api):

        if api is None:
            continue

        try:
            api.api_client.close()

        except Exception as error:
            print(
                f"Failed to close Kubernetes API client: {error}"
            )

# ==========================================
# TRANSMIT PENDING BATCHES
# ==========================================

def transmit_pending_kubernetes_batches():

    collector_client.transmit_pending_batches(
        send_function=send_kubernetes_batch
    )


# ==========================================
# CONTINUOUS KUBERNETES COLLECTOR
# ==========================================


def run_collector(collection_interval=30):

    if not API_KEY:
        raise RuntimeError(
            "Kubernetes collector API key not found. "
            "Check TELRYNOX_KUBERNETES_COLLECTOR_API_KEY "
            "in your .env file."
        )

    if not COLLECTOR_ID.strip():
        raise RuntimeError(
            "Kubernetes collector ID cannot be empty."
        )

    if collection_interval <= 0:
        raise ValueError(
            "Collection interval must be greater than zero."
        )

    core_api = None
    apps_api = None

    try:

        try:
            config.load_kube_config()

            core_api = client.CoreV1Api()
            apps_api = client.AppsV1Api()

            # Verify Kubernetes API connectivity.
            core_api.list_node()

        except (config.ConfigException, ApiException) as error:

            raise RuntimeError(
                f"Unable to connect to Kubernetes API: {error}"
            ) from error

        print("\n====================================")
        print("TELRYNOX KUBERNETES COLLECTOR STARTED")
        print("====================================")

        print(f"Hostname: {socket.gethostname()}")
        print(f"Collector ID: {COLLECTOR_ID}")
        print(f"API URL: {API_URL}")
        print(f"Collection interval: {collection_interval} seconds")
        print(f"Storage directory: {KUBERNETES_TELEMETRY_DIR}")

        try:

            while True:

                transmit_pending_kubernetes_batches()

                try:

                    records = collect_kubernetes_telemetry(
                        core_api,
                        apps_api
                    )

                except ApiException as error:

                    print(
                        f"Kubernetes API collection failed: {error}"
                    )

                    time.sleep(collection_interval)
                    continue

                if records:

                    telemetry_storage.save_telemetry(records)

                    batch = collector_client.create_telemetry_batch(
                        records=records,
                        collector_id=COLLECTOR_ID
                    )

                    telemetry_storage.enqueue_pending_batch(batch)

                    transmit_pending_kubernetes_batches()

                    print(
                        f"Collected {len(records)} Kubernetes records."
                    )

                else:
                    print(
                        "No Kubernetes telemetry records collected."
                    )

                print(
                    f"\nNext collection in "
                    f"{collection_interval} seconds."
                )

                time.sleep(collection_interval)

        except KeyboardInterrupt:

            print("\nKubernetes collector stopped by user.")

            print(
                "Unacknowledged batches remain in the "
                "persistent pending queue."
            )

    finally:

        close_kubernetes_clients(
            core_api=core_api,
            apps_api=apps_api
        )

# ==========================================
# APPLICATION ENTRY POINT
# ==========================================

if __name__ == "__main__":

    run_collector(collection_interval=30)
