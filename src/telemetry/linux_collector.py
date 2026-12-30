
import os
import sys
import time
import socket
import math
from pathlib import Path
from datetime import datetime, timezone

import psutil
from dotenv import load_dotenv


# ==========================================
# PROJECT CONFIGURATION
# ==========================================

PROJECT_ROOT = Path(__file__).resolve().parents[2]

sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv(PROJECT_ROOT / ".env")


# ==========================================
# LINUX-SPECIFIC STORAGE CONFIGURATION
# ==========================================

LINUX_TELEMETRY_DIR = (
    PROJECT_ROOT / "data" / "telemetry_linux"
)

LINUX_TELEMETRY_DIR.mkdir(
    parents=True,
    exist_ok=True
)

os.environ["TELRYNOX_TELEMETRY_DIR"] = str(
    LINUX_TELEMETRY_DIR
)


# ==========================================
# COLLECTOR CONFIGURATION
# ==========================================

API_URL = os.getenv(
    "TELRYNOX_API_URL",
    "http://127.0.0.1:8000/telemetry/batch"
)

COLLECTOR_ID = os.getenv(
    "TELRYNOX_LINUX_COLLECTOR_ID",
    "linux-server-collector-001"
)

API_KEY = os.getenv("TELRYNOX_LINUX_COLLECTOR_API_KEY")

if not COLLECTOR_ID.strip():
    raise RuntimeError(
        "Linux collector ID cannot be empty."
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
# FILESYSTEM FILTERING
# ==========================================

EXCLUDED_FILESYSTEM_TYPES = {
    "tmpfs",
    "devtmpfs",
    "overlay",
    "iso9660",
    "proc",
    "sysfs",
    "devpts",
    "cgroup",
    "cgroup2",
    "rootfs",
    "tracefs",
    "debugfs",
    "configfs",
    "fusectl",
    "mqueue",
    "hugetlbfs",
    "binfmt_misc",
}


def should_monitor_partition(partition):
    """
    Determine whether a filesystem should be monitored.

    Excludes read-only, temporary, virtual and Windows-mounted
    filesystems from Linux disk utilization monitoring.
    """

    filesystem_type = (
        getattr(partition, "fstype", "") or ""
    ).lower()

    mount_options = (
        getattr(partition, "opts", "") or ""
    ).split(",")

    if "ro" in mount_options:
        return False

    if filesystem_type in EXCLUDED_FILESYSTEM_TYPES:
        return False

    if filesystem_type == "9p":
        return False

    return True


# ==========================================
# NETWORK MEASUREMENT STATE
# ==========================================

previous_network = {}


# ==========================================
# COLLECT LINUX SERVER TELEMETRY
# ==========================================

def collect_linux_telemetry():

    global previous_network

    hostname = socket.gethostname()


    # ==========================================
    # CPU UTILIZATION
    # ==========================================

    cpu_usage = None

    try:
        cpu_usage = psutil.cpu_percent(interval=1)

    except (OSError, RuntimeError) as error:
        print(
            f"Unable to collect CPU utilization: {error}"
        )

    # ==========================================
    # MEMORY UTILIZATION
    # ==========================================

    memory_usage = None

    try:
        memory = psutil.virtual_memory()
        memory_usage = memory.percent

    except (OSError, RuntimeError) as error:
        print(
            f"Unable to collect memory utilization: {error}"
        )


    # ==========================================
    # COMMON TIMESTAMP
    # ==========================================

    timestamp = datetime.now(timezone.utc)


    # ==========================================
    # INITIAL TELEMETRY RECORDS
    # ==========================================

    telemetry_records = []

    if cpu_usage is not None:
        telemetry_records.append(
            TelemetryRecord(
                timestamp=timestamp,
                source_type="server",
                entity_id=hostname,
                metric_name="cpu_usage",
                metric_value=cpu_usage,
                unit="percent",
                hostname=hostname
            )
        )

    if memory_usage is not None:
        telemetry_records.append(
            TelemetryRecord(
                timestamp=timestamp,
                source_type="server",
                entity_id=hostname,
                metric_name="memory_usage",
                metric_value=memory_usage,
                unit="percent",
                hostname=hostname
            )
        )


    # ==========================================
    # DISK UTILIZATION - FILTERED PARTITIONS
    # ==========================================

    try:
        partitions = psutil.disk_partitions()

    except (OSError, RuntimeError) as error:
        print(f"Unable to discover disk partitions: {error}")
        partitions = []

    for partition in partitions:
        if not should_monitor_partition(partition):
            continue

        mountpoint = partition.mountpoint

        try:
            disk = psutil.disk_usage(mountpoint)

            telemetry_records.append(
                TelemetryRecord(
                    timestamp=timestamp,
                    source_type="server",
                    entity_id=hostname,
                    metric_name="disk_usage",
                    metric_value=disk.percent,
                    unit="percent",
                    hostname=hostname,
                    tags={"mountpoint": mountpoint}
                )
            )

        except (OSError, RuntimeError) as error:
            print(
                f"Unable to collect disk usage for "
                f"{mountpoint}: {error}"
            )
    # ==========================================
    # NETWORK COLLECTION
    # ==========================================

    network_interfaces = psutil.net_io_counters(
        pernic=True
    )

    # Handle unavailable network counter information.
    if network_interfaces is None:
        print(
            "Warning: Network counters unavailable. "
            "Skipping network telemetry for this collection."
        )
        network_interfaces = {}

    current_time = time.monotonic()

    current_network = {}

    for interface_name, network in network_interfaces.items():

        if network is None:
            print(
                f"Warning: Network counters unavailable "
                f"for interface {interface_name}. Skipping."
            )
            continue

        network_sent = network.bytes_sent
        network_received = network.bytes_recv

        if (
            not isinstance(network_sent, (int, float))
            or isinstance(network_sent, bool)
            or not math.isfinite(network_sent)
            or not isinstance(network_received, (int, float))
            or isinstance(network_received, bool)
            or not math.isfinite(network_received)
            or network_sent < 0
            or network_received < 0
        ):
            print(
                f"Warning: Invalid network counters for "
                f"interface {interface_name}. Skipping."
            )
            continue

        interface_tags = {
            "interface": interface_name
        }

        current_network[interface_name] = (
            network_sent,
            network_received,
            current_time
        )

        # ==========================================
        # CUMULATIVE BYTES SENT
        # ==========================================

        telemetry_records.append(
            TelemetryRecord(
                timestamp=timestamp,
                source_type="server",
                entity_id=hostname,
                metric_name="network_bytes_sent",
                metric_value=network_sent,
                unit="bytes",
                hostname=hostname,
                tags=interface_tags
            )
        )

        # ==========================================
        # CUMULATIVE BYTES RECEIVED
        # ==========================================

        telemetry_records.append(
            TelemetryRecord(
                timestamp=timestamp,
                source_type="server",
                entity_id=hostname,
                metric_name="network_bytes_received",
                metric_value=network_received,
                unit="bytes",
                hostname=hostname,
                tags=interface_tags
            )
        )

        # ==========================================
        # NETWORK THROUGHPUT
        # ==========================================

        if interface_name in previous_network:

            (
                previous_sent,
                previous_received,
                previous_time
            ) = previous_network[interface_name]

            elapsed_time = current_time - previous_time

            counters_valid = (
                network_sent >= previous_sent
                and network_received >= previous_received
            )

            if elapsed_time > 0 and counters_valid:

                upload_speed = (
                    network_sent - previous_sent
                ) / elapsed_time

                download_speed = (
                    network_received - previous_received
                ) / elapsed_time

                telemetry_records.extend([

                    TelemetryRecord(
                        timestamp=timestamp,
                        source_type="server",
                        entity_id=hostname,
                        metric_name="network_upload_bytes_per_sec",
                        metric_value=upload_speed,
                        unit="bytes/sec",
                        hostname=hostname,
                        tags=interface_tags
                    ),

                    TelemetryRecord(
                        timestamp=timestamp,
                        source_type="server",
                        entity_id=hostname,
                        metric_name="network_download_bytes_per_sec",
                        metric_value=download_speed,
                        unit="bytes/sec",
                        hostname=hostname,
                        tags=interface_tags
                    )

                ])

            elif not counters_valid:

                print(
                    f"Network counter reset detected: "
                    f"{interface_name}"
                )

        else:

            print(
                f"Network interface detected: {interface_name}"
            )

            print(
                "Throughput will be calculated "
                "from the next observation."
            )

    previous_network = current_network

    return telemetry_records


# ==========================================
# SEND ONE LINUX TELEMETRY BATCH
# ==========================================

def send_linux_batch(batch):

    return collector_client.send_batch(
        batch=batch,
        api_url=API_URL,
        collector_id=COLLECTOR_ID,
        headers=HEADERS
    )


# ==========================================
# TRANSMIT PENDING LINUX BATCHES
# ==========================================

def transmit_pending_linux_batches():

    collector_client.transmit_pending_batches(
        send_function=send_linux_batch
    )


# ==========================================
# CONTINUOUS LINUX COLLECTOR
# ==========================================

def run_collector(collection_interval=5):

    if not API_KEY:

        raise RuntimeError(
            "Collector API key not found. "
            "Check TELRYNOX_LINUX_COLLECTOR_API_KEY in your .env file."
        )

    if collection_interval <= 0:

        raise ValueError(
            "Collection interval must be greater than zero."
        )

    print("\n====================================")
    print("TELRYNOX LINUX COLLECTOR STARTED")
    print("====================================")

    print(f"Hostname: {socket.gethostname()}")
    print(f"Collector ID: {COLLECTOR_ID}")
    print(f"API URL: {API_URL}")
    print(f"Collection interval: {collection_interval} seconds")
    print(f"Storage directory: {LINUX_TELEMETRY_DIR}")

    try:

        while True:

            # First process previously queued batches.
            transmit_pending_linux_batches()

            # Collect current Linux telemetry.
            records = collect_linux_telemetry()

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
                transmit_pending_linux_batches()

            print(
                f"\nNext collection in {collection_interval} seconds."
            )

            time.sleep(collection_interval)

    except KeyboardInterrupt:

        print("\nLinux collector stopped by user.")

        print(
            "Any unacknowledged batches remain "
            "in the persistent pending queue."
        )


# ==========================================
# APPLICATION ENTRY POINT
# ==========================================

if __name__ == "__main__":

    run_collector(collection_interval=5)
