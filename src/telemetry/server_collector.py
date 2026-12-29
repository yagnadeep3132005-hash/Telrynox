
import os
import sys
import time
import socket
import uuid
import requests

from pathlib import Path
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from dotenv import load_dotenv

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
# CREATE A UNIQUE TELEMETRY BATCH
# ==========================================

def create_telemetry_batch(records):

    return {
        "batch_id": str(uuid.uuid4()),

        "collector_id": COLLECTOR_ID,

        "records": [
            record.model_dump(mode="json")
            for record in records
        ]
    }

# ==========================================
# RETRY HELPERS
# ==========================================

def get_retry_after_seconds(response):

    retry_after = response.headers.get("Retry-After")

    if not retry_after:
        return None

    # Retry-After can be a number of seconds.
    try:
        return max(1, int(retry_after))
    except ValueError:
        pass

    # It can also be an HTTP date.
    try:
        retry_time = parsedate_to_datetime(retry_after)

        if retry_time.tzinfo is None:
            retry_time = retry_time.replace(
                tzinfo=timezone.utc
            )

        delay = (
            retry_time - datetime.now(timezone.utc)
        ).total_seconds()

        return max(1, int(delay))

    except (TypeError, ValueError, OverflowError):
        return None


def schedule_batch_retry(batch, reason, retry_after=None):

    batch_id = batch["batch_id"]

    state = get_retry_state(batch_id)

    attempts = state["attempts"] + 1

    # Exponential backoff.
    delay = min(
        INITIAL_RETRY_DELAY * (2 ** (attempts - 1)),
        MAX_RETRY_DELAY
    )

    # Respect the server's Retry-After instruction.
    if retry_after is not None:
        delay = retry_after

    next_retry = (
        datetime.now(timezone.utc)
        + timedelta(seconds=delay)
    ).isoformat()

    update_retry_state(
        batch_id=batch_id,
        attempts=attempts,
        next_retry_at=next_retry,
        last_error=str(reason)
    )

    print("\nBATCH RETRY SCHEDULED")
    print(f"Batch ID: {batch_id}")
    print(f"Attempt: {attempts}")
    print(f"Next retry in: {delay} seconds")
    print(f"Reason: {reason}")

# ==========================================
# SEND ONE PENDING BATCH
# ==========================================

def send_batch(batch):

    try:

        response = requests.post(
            API_URL,
            json=batch,
            headers=HEADERS,
            timeout=15
        )

        response.raise_for_status()

        result = response.json()

        # Validate API acknowledgement.
        if result.get("status") != "accepted":

            reason = "API did not acknowledge the batch."

            schedule_batch_retry(batch, reason)

            return False

        if result.get("total_records") != len(batch["records"]):

            reason = "API acknowledgement record count mismatch."

            schedule_batch_retry(batch, reason)

            return False

        if result.get("collector_id") != COLLECTOR_ID:

            reason = "API acknowledgement collector ID mismatch."

            schedule_batch_retry(batch, reason)

            return False

        print("\nAPI TRANSMISSION SUCCESSFUL")
        print(f"Batch ID: {batch['batch_id']}")
        print(f"Collector: {result['collector_id']}")
        print(f"Records accepted: {result['total_records']}")
        print(f"Duplicate retry: {result.get('duplicate', False)}")

        return True

    except requests.exceptions.HTTPError as error:

        status_code = error.response.status_code

        print("\nAPI REJECTED THE BATCH")
        print(f"HTTP status: {status_code}")
        print(f"Reason: {error}")

        # Temporary HTTP errors.
        if status_code in (408, 429) or 500 <= status_code <= 599:

            retry_after = get_retry_after_seconds(
                error.response
            )

            schedule_batch_retry(
                batch=batch,
                reason=error,
                retry_after=retry_after
            )

        # Permanent client-side errors.
        else:

            move_batch_to_dead_letter(
                batch=batch,
                reason=str(error),
                status_code=status_code
            )

        return False

    except requests.RequestException as error:

        print("\nAPI TRANSMISSION FAILED")
        print(f"Reason: {error}")

        schedule_batch_retry(
            batch=batch,
            reason=error
        )

        return False

    except ValueError as error:

        print("\nINVALID API RESPONSE")
        print(f"Reason: {error}")

        schedule_batch_retry(
            batch=batch,
            reason=error
        )

        return False


# ==========================================
# PROCESS PENDING BATCHES
# ==========================================

def transmit_pending_batches():

    batches = load_pending_batches()

    if not batches:
        print("\nNo pending batches.")
        return

    print(f"\nPending batches: {len(batches)}")

    for batch in batches:

        batch_id = batch["batch_id"]

        print(f"\nProcessing batch: {batch_id}")

        # Respect the persistent retry schedule.
        if not is_retry_due(batch_id):

            state = get_retry_state(batch_id)

            print("Retry not due yet.")
            print(
                f"Next retry: {state['next_retry_at']}"
            )

            continue

        successful = send_batch(batch)

        if successful:

            remove_pending_batch(batch_id)

            clear_retry_state(batch_id)

            print("Batch acknowledged and removed.")

        else:

            print(
                "Batch was not acknowledged. "
                "Its retry state has been handled."
            )

    print("\nPending batch processing completed.")


# ==========================================
# CONTINUOUS MONITORING
# ==========================================

def run_collector(collection_interval=5):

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
