
import requests

from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
import uuid
from src.telemetry import telemetry_storage


# ==========================================
# SHARED RETRY CONFIGURATION
# ==========================================

INITIAL_RETRY_DELAY = 5
MAX_RETRY_DELAY = 300


# ==========================================
# CREATE A UNIQUE TELEMETRY BATCH
# ==========================================

def create_telemetry_batch(records, collector_id):

    return {
        "batch_id": str(uuid.uuid4()),
        "collector_id": collector_id,
        "records": [
            record.model_dump(mode="json")
            for record in records
        ],
    }


# ==========================================
# READ SERVER RETRY-AFTER INSTRUCTION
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


# ==========================================
# SCHEDULE BATCH RETRY
# ==========================================


def schedule_batch_retry(
    batch,
    reason,
    retry_after=None,
    initial_retry_delay=INITIAL_RETRY_DELAY,
    max_retry_delay=MAX_RETRY_DELAY,
    storage=None,
):
    storage = storage or telemetry_storage

    batch_id = batch["batch_id"]

    state = storage.get_retry_state(batch_id)
    attempts = state["attempts"] + 1

    delay = min(
        initial_retry_delay * (2 ** (attempts - 1)),
        max_retry_delay,
    )

    if retry_after is not None:
        delay = retry_after

    next_retry = (
        datetime.now(timezone.utc)
        + timedelta(seconds=delay)
    ).isoformat()

    storage.update_retry_state(
        batch_id=batch_id,
        attempts=attempts,
        next_retry_at=next_retry,
        last_error=str(reason),
    )

    print("\nBATCH RETRY SCHEDULED")
    print(f"Batch ID: {batch_id}")
    print(f"Attempt: {attempts}")
    print(f"Next retry in: {delay} seconds")
    print(f"Reason: {reason}")



# ==========================================
# SEND ONE PENDING BATCH
# ==========================================


def send_batch(
    batch,
    api_url,
    collector_id,
    headers,
    storage=None,
):
    storage = storage or telemetry_storage

    try:
        response = requests.post(
            api_url,
            json=batch,
            headers=headers,
            timeout=15,
        )

        response.raise_for_status()
        result = response.json()

        if not isinstance(result, dict):
            schedule_batch_retry(
                batch,
                "API returned an invalid acknowledgement format.",
                storage=storage,
            )
            return False

        if result.get("status") != "accepted":
            schedule_batch_retry(
                batch,
                "API did not acknowledge the batch.",
                storage=storage,
            )
            return False

        if result.get("total_records") != len(batch["records"]):
            schedule_batch_retry(
                batch,
                "API acknowledgement record count mismatch.",
                storage=storage,
            )
            return False

        if result.get("collector_id") != collector_id:
            schedule_batch_retry(
                batch,
                "API acknowledgement collector ID mismatch.",
                storage=storage,
            )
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

        if status_code in (408, 429) or 500 <= status_code <= 599:
            retry_after = get_retry_after_seconds(error.response)

            schedule_batch_retry(
                batch=batch,
                reason=error,
                retry_after=retry_after,
                storage=storage,
            )
        else:
            storage.move_batch_to_dead_letter(
                batch=batch,
                reason=str(error),
                status_code=status_code,
            )

        return False

    except requests.RequestException as error:
        print("\nAPI TRANSMISSION FAILED")
        print(f"Reason: {error}")

        schedule_batch_retry(
            batch=batch,
            reason=error,
            storage=storage,
        )

        return False

    except ValueError as error:
        print("\nINVALID API RESPONSE")
        print(f"Reason: {error}")

        schedule_batch_retry(
            batch=batch,
            reason=error,
            storage=storage,
        )

        return False



# ==========================================
# PROCESS PENDING BATCHES
# ==========================================


def transmit_pending_batches(send_function, storage=None):
    storage = storage or telemetry_storage

    batches = storage.load_pending_batches()

    pending_batch_ids = {
        batch["batch_id"]
        for batch in batches
    }

    removed_count = storage.reconcile_retry_states(
        pending_batch_ids
    )

    if removed_count:
        print(
            f"\nRemoved {removed_count} stale retry state(s)."
        )

    if not batches:
        print("\nNo pending batches.")
        return

    print(f"\nPending batches: {len(batches)}")

    for batch in batches:
        batch_id = batch["batch_id"]

        print(f"\nProcessing batch: {batch_id}")

        if not storage.is_retry_due(batch_id):
            state = storage.get_retry_state(batch_id)

            print("Retry not due yet.")
            print(f"Next retry: {state['next_retry_at']}")

            continue

        successful = send_function(batch)

        if successful:
            storage.remove_pending_batch(batch_id)
            storage.clear_retry_state(batch_id)

            print("Batch acknowledged and removed.")

        else:
            print(
                "Batch was not acknowledged. "
                "Its retry state has been handled."
            )

    print("\nPending batch processing completed.")
