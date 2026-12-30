
import os
import sys
import time
import socket
from src.telemetry import collector_client
from pathlib import Path
from datetime import datetime, timezone
from dotenv import load_dotenv
import requests
import psutil


# ==========================================
# PROJECT CONFIGURATION
# ==========================================

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv(PROJECT_ROOT / ".env")

from src.telemetry.schemas import TelemetryRecord

from src.telemetry.telemetry_storage import (
    save_telemetry,
    enqueue_pending_batch,
    load_pending_batches,
    remove_pending_batch,
    get_retry_state,
    update_retry_state,
    clear_retry_state,
    is_retry_due,
    move_batch_to_dead_letter
)



# ==========================================
# COLLECTOR CONFIGURATION
# ==========================================

API_URL = os.getenv(
    "TELRYNOX_API_URL",
    "http://127.0.0.1:8001/telemetry/batch"
)

COLLECTOR_ID = os.getenv(
    "TELRYNOX_COLLECTOR_ID",
    "windows-server-collector-001"
)

API_KEY = os.getenv("TELRYNOX_COLLECTOR_API_KEY")

if not API_KEY:
    raise RuntimeError(
        "Collector API key not found. "
        "Check TELRYNOX_COLLECTOR_API_KEY in your .env file."
    )

if not COLLECTOR_ID.strip():
    raise RuntimeError(
        "Collector ID cannot be empty. "
        "Check TELRYNOX_COLLECTOR_ID in your .env file."
    )

HEADERS = {
    "Authorization": f"Bearer {API_KEY}"
}




# ==========================================
# RETRY CONFIGURATION
# ==========================================

INITIAL_RETRY_DELAY = 5
MAX_RETRY_DELAY = 300

# ==========================================
# NETWORK MEASUREMENT STATE
# ==========================================

# Stores independent counter snapshots for each interface.
previous_network = {}


# ==========================================
# COLLECT SERVER TELEMETRY
# ==========================================


def collect_server_telemetry():

    global previous_network

    hostname = socket.gethostname()

    # ==========================================
    # CPU UTILIZATION
    # ==========================================

    cpu_usage = psutil.cpu_percent(interval=1)

    # ==========================================
    # MEMORY UTILIZATION
    # ==========================================

    memory = psutil.virtual_memory()
    memory_usage = memory.percent

    # ==========================================
    # COMMON TIMESTAMP
    # ==========================================

    timestamp = datetime.now(timezone.utc)

    # ==========================================
    # DISK UTILIZATION - ALL PARTITIONS
    # ==========================================

    disk_records = []

    for partition in psutil.disk_partitions():

        mountpoint = partition.mountpoint

        try:
            disk = psutil.disk_usage(mountpoint)

            disk_records.append(
                TelemetryRecord(
                    timestamp=timestamp,
                    source_type="server",
                    entity_id=hostname,
                    metric_name="disk_usage",
                    metric_value=disk.percent,
                    unit="percent",
                    hostname=hostname,
                    tags={
                        "mountpoint": mountpoint
                    }
                )
            )

        except (PermissionError, OSError) as error:

            print(
                f"Unable to collect disk usage for "
                f"{mountpoint}: {error}"
            )

            continue

    # ==========================================
    # NETWORK COLLECTION
    # ==========================================

    network_interfaces = psutil.net_io_counters(pernic=True)

    current_time = time.monotonic()

    telemetry_records = [

        TelemetryRecord(
            timestamp=timestamp,
            source_type="server",
            entity_id=hostname,
            metric_name="cpu_usage",
            metric_value=cpu_usage,
            unit="percent",
            hostname=hostname
        ),

        TelemetryRecord(
            timestamp=timestamp,
            source_type="server",
            entity_id=hostname,
            metric_name="memory_usage",
            metric_value=memory_usage,
            unit="percent",
            hostname=hostname
        )

    ]

    # Add all disk records to the main telemetry collection.
    telemetry_records.extend(disk_records)

    # Store the current snapshots for interfaces detected in this cycle.
    current_network = {}

    # ==========================================
    # INDIVIDUAL NETWORK INTERFACE COLLECTION
    # ==========================================

    for interface_name, network in network_interfaces.items():

        network_sent = network.bytes_sent
        network_received = network.bytes_recv

        # Identify the interface using tags.
        interface_tags = {
            "interface": interface_name
        }

        # Store the current interface counters.
        current_network[interface_name] = (
            network_sent,
            network_received,
            current_time
        )

        # Cumulative bytes sent.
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

        # Cumulative bytes received.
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
        # NETWORK THROUGHPUT CALCULATION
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
                    f"\nWARNING: Network counter reset detected "
                    f"on interface: {interface_name}"
                )

                print("Throughput skipped for this observation.")

        else:

            # First observation for this interface.
            # Establish a baseline before calculating throughput.
            print(
                f"\nNetwork interface detected: {interface_name}"
            )

            print("Throughput will be calculated from the next observation.")

    # Replace previous snapshots.
    # Interfaces absent from this cycle are no longer tracked.
    previous_network = current_network

    return telemetry_records




# ==========================================
# SHARED DELIVERY COMPATIBILITY WRAPPERS
# ==========================================

def create_telemetry_batch(records):

    return collector_client.create_telemetry_batch(
        records=records,
        collector_id=COLLECTOR_ID,
    )


def get_retry_after_seconds(response):

    return collector_client.get_retry_after_seconds(response)


def schedule_batch_retry(batch, reason, retry_after=None):

    return collector_client.schedule_batch_retry(
        batch=batch,
        reason=reason,
        retry_after=retry_after,
        initial_retry_delay=INITIAL_RETRY_DELAY,
        max_retry_delay=MAX_RETRY_DELAY,
    )


def send_batch(batch):

    return collector_client.send_batch(
        batch=batch,
        api_url=API_URL,
        collector_id=COLLECTOR_ID,
        headers=HEADERS,
    )


def transmit_pending_batches():

    return collector_client.transmit_pending_batches(
        send_function=send_batch
    )



# ==========================================
# CONTINUOUS MONITORING
# ==========================================

def run_collector(collection_interval=5):

    if collection_interval <= 0:
        raise ValueError(
            "Collection interval must be greater than zero."
        )

    print("TELRYNOX CONTINUOUS SERVER MONITORING")
    print("Collector authentication enabled.")
    print("Persistent retry and dead-letter handling enabled.")
    print("Persistent batch queue enabled.")
    print("Per-interface network monitoring enabled.")
    print("Press CTRL+C to stop monitoring.")
    print("=" * 50)

    try:

        # Retry existing pending batches before collecting new telemetry.
        transmit_pending_batches()

        while True:

            # 1. Collect new telemetry.
            records = collect_server_telemetry()

            # 2. Preserve CSV history.
            save_telemetry(records)

            # 3. Generate a unique batch ID.
            batch = create_telemetry_batch(records)

            # 4. Persist batch before attempting transmission.
            enqueue_pending_batch(batch)

            # 5. Deliver pending batches.
            transmit_pending_batches()

            print("\nNEW TELEMETRY BATCH")
            print("-" * 50)

            for record in records:
                print(record.model_dump())

            print(f"\nWaiting {collection_interval} seconds...")
            time.sleep(collection_interval)

    except KeyboardInterrupt:

        print("\nMonitoring stopped by user.")
        print("Pending batches remain saved for future retries.")
        print("Telrynox collector shut down successfully.")


# ==========================================
# APPLICATION ENTRY POINT
# ==========================================

if __name__ == "__main__":

    run_collector(collection_interval=5)
