
import os
import sys
import time
import socket
import math
from pathlib import Path
from datetime import datetime, timezone

import docker
from dotenv import load_dotenv


# ==========================================
# PROJECT CONFIGURATION
# ==========================================

PROJECT_ROOT = Path(__file__).resolve().parents[2]

sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv(PROJECT_ROOT / ".env")


# ==========================================
# DOCKER-SPECIFIC STORAGE CONFIGURATION
# ==========================================

DOCKER_TELEMETRY_DIR = (
    PROJECT_ROOT / "data" / "telemetry_docker"
)

DOCKER_TELEMETRY_DIR.mkdir(
    parents=True,
    exist_ok=True
)

# Set this before importing shared storage modules.
os.environ["TELRYNOX_TELEMETRY_DIR"] = str(
    DOCKER_TELEMETRY_DIR
)

os.environ["TELRYNOX_TELEMETRY_FILENAME"] = (
    "docker_telemetry.csv"
)


# ==========================================
# COLLECTOR CONFIGURATION
# ==========================================

API_URL = os.getenv(
    "TELRYNOX_API_URL",
    "http://127.0.0.1:8000/telemetry/batch"
)

COLLECTOR_ID = os.getenv(
    "TELRYNOX_DOCKER_COLLECTOR_ID",
    "docker-monitor-collector-001"
)

API_KEY = os.getenv(
    "TELRYNOX_DOCKER_COLLECTOR_API_KEY"
)

if not COLLECTOR_ID.strip():
    raise RuntimeError(
        "Docker collector ID cannot be empty."
    )

HEADERS = {
    "Authorization": f"Bearer {API_KEY}"
}


# ==========================================
# IMPORT SHARED TELEMETRY COMPONENTS
# ==========================================

from src.telemetry.schemas import TelemetryRecord
from src.telemetry import collector_client
from src.telemetry import telemetry_storage


# ==========================================
# NETWORK MEASUREMENT STATE
# ==========================================

previous_network = {}


# ==========================================
# HELPER: CREATE TELEMETRY RECORD
# ==========================================

def create_record(
    timestamp,
    container,
    hostname,
    metric_name,
    metric_value,
    unit,
    status
):

    return TelemetryRecord(
        timestamp=timestamp,
        source_type="container",
        entity_id=container.id,
        metric_name=metric_name,
        metric_value=metric_value,
        unit=unit,
        hostname=hostname,
        tags={
            "container_name": container.name,
            "image": str(container.image.tags[0])
            if container.image.tags
            else "unknown",
            "status": str(status)
        }
    )


# ==========================================
# COLLECT DOCKER CPU STATISTICS
# ==========================================

def collect_cpu_metrics(
    stats,
    timestamp,
    container,
    hostname,
    status
):
    records = []

    if not isinstance(stats, dict):
        return records

    cpu_stats = stats.get("cpu_stats")
    precpu_stats = stats.get("precpu_stats")

    if not isinstance(cpu_stats, dict):
        return records

    if not isinstance(precpu_stats, dict):
        return records

    cpu_usage = cpu_stats.get("cpu_usage")
    previous_cpu_usage = precpu_stats.get("cpu_usage")

    if not isinstance(cpu_usage, dict):
        return records

    if not isinstance(previous_cpu_usage, dict):
        return records

    current_cpu = cpu_usage.get("total_usage")
    previous_cpu = previous_cpu_usage.get("total_usage")

    current_system = cpu_stats.get("system_cpu_usage")
    previous_system = precpu_stats.get("system_cpu_usage")

    values = [
        current_cpu,
        previous_cpu,
        current_system,
        previous_system
    ]

    if any(
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        for value in values
    ):
        return records

    cpu_delta = current_cpu - previous_cpu
    system_delta = current_system - previous_system

    online_cpus = cpu_stats.get("online_cpus")

    if online_cpus is None:
        percpu_usage = cpu_usage.get("percpu_usage", [])
        online_cpus = len(percpu_usage) if isinstance(percpu_usage, list) else 0

    if (
        isinstance(online_cpus, bool)
        or not isinstance(online_cpus, int)
        or online_cpus <= 0
    ):
        return records

    if cpu_delta < 0 or system_delta <= 0:
        return records

    cpu_usage_percentage = (
        cpu_delta / system_delta
    ) * online_cpus * 100

    if not math.isfinite(cpu_usage_percentage):
        return records

    records.append(
        create_record(
            timestamp,
            container,
            hostname,
            "container_cpu_usage",
            cpu_usage_percentage,
            "percent",
            status
        )
    )

    return records


# ==========================================
# COLLECT DOCKER MEMORY STATISTICS
# ==========================================

def collect_memory_metrics(
    stats,
    timestamp,
    container,
    hostname,
    status
):

    records = []

    memory_stats = stats.get("memory_stats", {})

    memory_usage = memory_stats.get("usage")
    memory_limit = memory_stats.get("limit")

    if memory_usage is None or memory_limit is None:
        return records

    if (
        isinstance(memory_usage, bool)
        or not isinstance(memory_usage, (int, float))
        or isinstance(memory_limit, bool)
        or not isinstance(memory_limit, (int, float))
    ):
        return records

    if (
        not math.isfinite(memory_usage)
        or not math.isfinite(memory_limit)
    ):
        return records

    if memory_usage < 0 or memory_limit <= 0:
        return records

    memory_percentage = (
        memory_usage / memory_limit
    ) * 100

    records.extend([

        create_record(
            timestamp,
            container,
            hostname,
            "container_memory_usage",
            memory_usage,
            "bytes",
            status
        ),

        create_record(
            timestamp,
            container,
            hostname,
            "container_memory_limit",
            memory_limit,
            "bytes",
            status
        ),

        create_record(
            timestamp,
            container,
            hostname,
            "container_memory_usage_percent",
            memory_percentage,
            "percent",
            status
        )

    ])

    return records


# ==========================================
# COLLECT DOCKER NETWORK STATISTICS
# ==========================================

def collect_network_metrics(
    stats,
    timestamp,
    container,
    hostname,
    status
):

    current_time = time.monotonic()

    networks = stats.get("networks")

    if not isinstance(networks, dict):
        return []

    total_received = 0
    total_sent = 0

    for interface in networks.values():

        if not isinstance(interface, dict):
            return []

        total_received_value = interface.get("rx_bytes", 0)
        total_sent_value = interface.get("tx_bytes", 0)

        if (
            isinstance(total_received_value, bool)
            or not isinstance(total_received_value, int)
            or isinstance(total_sent_value, bool)
            or not isinstance(total_sent_value, int)
        ):
            return []

        if total_received_value < 0 or total_sent_value < 0:
            return []

        total_received += total_received_value
        total_sent += total_sent_value

    records = [

        create_record(
            timestamp,
            container,
            hostname,
            "container_network_bytes_received",
            total_received,
            "bytes",
            status
        ),

        create_record(
            timestamp,
            container,
            hostname,
            "container_network_bytes_sent",
            total_sent,
            "bytes",
            status
        )

    ]

    previous = previous_network.get(container.id)

    if previous:

        previous_received, previous_sent, previous_time = previous

        elapsed_time = current_time - previous_time

        counters_valid = (
            total_received >= previous_received
            and total_sent >= previous_sent
        )

        if elapsed_time > 0 and counters_valid:

            receive_speed = (
                total_received - previous_received
            ) / elapsed_time

            transmit_speed = (
                total_sent - previous_sent
            ) / elapsed_time

            records.extend([

                create_record(
                    timestamp,
                    container,
                    hostname,
                    "container_network_receive_bytes_per_sec",
                    receive_speed,
                    "bytes/sec",
                    status
                ),

                create_record(
                    timestamp,
                    container,
                    hostname,
                    "container_network_transmit_bytes_per_sec",
                    transmit_speed,
                    "bytes/sec",
                    status
                )

            ])

        elif not counters_valid:

            print(
                f"Network counter reset detected: "
                f"{container.name}"
            )

    previous_network[container.id] = (
        total_received,
        total_sent,
        current_time
    )

    return records


# ==========================================
# COLLECT DOCKER BLOCK I/O STATISTICS
# ==========================================

def collect_disk_metrics(
        stats,
        timestamp,
        container,
        hostname,
        status
    ):

        blkio_stats = stats.get("blkio_stats")

        if not isinstance(blkio_stats, dict):
            return []

        io_entries = blkio_stats.get(
            "io_service_bytes_recursive"
        )

        if not isinstance(io_entries, list):
            return []

        total_read = 0
        total_write = 0

        for entry in io_entries:

            if not isinstance(entry, dict):
                return []

            operation = entry.get("op")
            value = entry.get("value")

            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or value < 0
            ):
                return []

            operation = str(operation).lower()

            if operation == "read":
                total_read += value

            elif operation == "write":
                total_write += value

        return [
            create_record(
                timestamp,
                container,
                hostname,
                "container_disk_read_bytes",
                total_read,
                "bytes",
                status
            ),
            create_record(
                timestamp,
                container,
                hostname,
                "container_disk_write_bytes",
                total_write,
                "bytes",
                status
            )
        ]


# ==========================================
# COLLECT ALL DOCKER CONTAINER TELEMETRY
# ==========================================


def collect_docker_telemetry(client):

    hostname = socket.gethostname()

    timestamp = datetime.now(timezone.utc)

    telemetry_records = []

    containers = client.containers.list(all=True)

    for container in containers:

        try:

            container.reload()

            status = container.status

            restart_count = container.attrs.get(
                "RestartCount",
                0
            )

            # Collect lifecycle metrics for all containers.

            telemetry_records.extend([

                create_record(
                    timestamp,
                    container,
                    hostname,
                    "container_running",
                    1 if status == "running" else 0,
                    "boolean",
                    status
                ),

                create_record(
                    timestamp,
                    container,
                    hostname,
                    "container_restart_count",
                    restart_count,
                    "count",
                    status
                )

            ])

            # Live statistics are available for running containers.

            if status != "running":
                continue

            stats = container.stats(stream=False)

            if not isinstance(stats, dict):

                print(
                    f"Invalid Docker statistics response for "
                    f"{container.name}. Skipping resource metrics."
                )

                continue

            # Collect each metric independently.
            # A failure in one collector must not stop the others.

            metric_collectors = [
                ("CPU", collect_cpu_metrics),
                ("Memory", collect_memory_metrics),
                ("Network", collect_network_metrics),
                ("Disk", collect_disk_metrics),
            ]

            for metric_name, collector in metric_collectors:

                try:

                    records = collector(
                        stats,
                        timestamp,
                        container,
                        hostname,
                        status
                    )

                    telemetry_records.extend(records)

                except Exception as error:

                    print(
                        f"Unable to collect {metric_name} metrics "
                        f"for container {container.name}: {error}"
                    )

        except docker.errors.DockerException as error:

            print(
                f"Unable to collect container "
                f"{container.name}: {error}"
            )

            continue

    return telemetry_records



# ==========================================
# SEND ONE DOCKER TELEMETRY BATCH
# ==========================================

def send_docker_batch(batch):

    return collector_client.send_batch(
        batch=batch,
        api_url=API_URL,
        collector_id=COLLECTOR_ID,
        headers=HEADERS
    )


# ==========================================
# TRANSMIT PENDING DOCKER BATCHES
# ==========================================

def transmit_pending_docker_batches():

    collector_client.transmit_pending_batches(
        send_function=send_docker_batch
    )


# ==========================================
# CONTINUOUS DOCKER COLLECTOR
# ==========================================

def run_collector(collection_interval=5):

    if not API_KEY:

        raise RuntimeError(
            "Docker collector API key not found. "
            "Check TELRYNOX_DOCKER_COLLECTOR_API_KEY "
            "in your .env file."
        )

    if collection_interval <= 0:

        raise ValueError(
            "Collection interval must be greater than zero."
        )

    try:

        client = docker.from_env()

        client.ping()

    except docker.errors.DockerException as error:

        raise RuntimeError(
            f"Unable to connect to Docker Engine: {error}"
        ) from error

    print("\n====================================")
    print("TELRYNOX DOCKER COLLECTOR STARTED")
    print("====================================")

    print(f"Hostname: {socket.gethostname()}")
    print(f"Collector ID: {COLLECTOR_ID}")
    print(f"API URL: {API_URL}")
    print(f"Collection interval: {collection_interval} seconds")
    print(f"Storage directory: {DOCKER_TELEMETRY_DIR}")

    try:

        while True:

            # First process previously queued batches.
            transmit_pending_docker_batches()

            # Collect current Docker telemetry.
            records = collect_docker_telemetry(client)

            if records:

                # Save local CSV backup.
                telemetry_storage.save_telemetry(records)

                # Create a unique batch.
                batch = collector_client.create_telemetry_batch(
                    records=records,
                    collector_id=COLLECTOR_ID
                )

                # Persist before attempting transmission.
                telemetry_storage.enqueue_pending_batch(batch)

                # Immediately attempt delivery.
                transmit_pending_docker_batches()

                print(
                    f"Collected {len(records)} telemetry records."
                )

            else:

                print("No Docker telemetry records collected.")

            print(
                f"\nNext collection in {collection_interval} seconds."
            )

            time.sleep(collection_interval)

    except KeyboardInterrupt:

        print("\nDocker collector stopped by user.")

        print(
            "Any unacknowledged batches remain "
            "in the persistent pending queue."
        )

    finally:

        client.close()


# ==========================================
# APPLICATION ENTRY POINT
# ==========================================

if __name__ == "__main__":

    run_collector(collection_interval=5)
