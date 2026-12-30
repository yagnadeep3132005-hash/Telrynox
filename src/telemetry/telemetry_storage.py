
import csv
import json
import os

from pathlib import Path
from datetime import datetime, timezone

from src.telemetry.schemas import TelemetryRecord



# ==========================================
# PROJECT PATHS
# ==========================================

PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Allow individual collectors to use separate storage.
# If no environment variable is provided, preserve
# the existing Windows/default storage directory.
TELEMETRY_DIR = Path(
    os.getenv(
        "TELRYNOX_TELEMETRY_DIR",
        str(PROJECT_ROOT / "data" / "telemetry")
    )
)

TELEMETRY_FILENAME = os.getenv(
    "TELRYNOX_TELEMETRY_FILENAME",
    "server_telemetry.csv"
)

TELEMETRY_FILE = TELEMETRY_DIR / TELEMETRY_FILENAME

PENDING_QUEUE_FILE = TELEMETRY_DIR / "pending_batches.json"

RETRY_STATE_FILE = TELEMETRY_DIR / "retry_state.json"

DEAD_LETTER_FILE = TELEMETRY_DIR / "dead_letter_batches.json"


# ==========================================
# GENERIC JSON STORAGE
# ==========================================

def _load_json_list(file_path: Path) -> list[dict]:

    TELEMETRY_DIR.mkdir(parents=True, exist_ok=True)

    if not file_path.exists():
        return []

    with open(
        file_path,
        mode="r",
        encoding="utf-8"
    ) as file:

        data = json.load(file)

    if not isinstance(data, list):
        raise ValueError(
            f"{file_path.name} must contain a JSON list."
        )

    return data


def _save_json_list(file_path: Path, data: list[dict]):

    TELEMETRY_DIR.mkdir(parents=True, exist_ok=True)

    temporary_file = file_path.with_suffix(
        file_path.suffix + ".tmp"
    )

    with open(
        temporary_file,
        mode="w",
        encoding="utf-8"
    ) as file:

        json.dump(
            data,
            file,
            indent=4
        )

        file.flush()
        os.fsync(file.fileno())

    # Atomically replace the previous file.
    temporary_file.replace(file_path)


# ==========================================
# LOCAL CSV BACKUP
# ==========================================

def save_telemetry(records: list[TelemetryRecord]):

    TELEMETRY_DIR.mkdir(parents=True, exist_ok=True)

    file_exists = TELEMETRY_FILE.exists()

    with open(
        TELEMETRY_FILE,
        mode="a",
        newline="",
        encoding="utf-8"
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=[
                "timestamp",
                "source_type",
                "entity_id",
                "metric_name",
                "metric_value",
                "unit",
                "hostname",
                "tags"
            ]
        )

        if not file_exists:
            writer.writeheader()

        for record in records:
            writer.writerow(
                record.model_dump(mode="json")
            )

        file.flush()
        os.fsync(file.fileno())

    print(
        f"Saved {len(records)} telemetry records to CSV."
    )


# ==========================================
# PENDING BATCH QUEUE
# ==========================================

def load_pending_batches() -> list[dict]:

    return _load_json_list(PENDING_QUEUE_FILE)


def _save_pending_batches(batches: list[dict]):

    _save_json_list(
        PENDING_QUEUE_FILE,
        batches
    )


def enqueue_pending_batch(batch: dict):

    batches = load_pending_batches()

    existing_ids = {
        item["batch_id"]
        for item in batches
    }

    if batch["batch_id"] in existing_ids:
        return

    batches.append(batch)

    _save_pending_batches(batches)

    print(
        f"Batch queued: {batch['batch_id']}"
    )


def remove_pending_batch(batch_id: str):

    batches = load_pending_batches()

    updated_batches = [
        batch
        for batch in batches
        if batch["batch_id"] != batch_id
    ]

    _save_pending_batches(updated_batches)

    print(
        f"Removed acknowledged batch: {batch_id}"
    )


# ==========================================
# RETRY STATE
# ==========================================

def load_retry_state() -> list[dict]:

    return _load_json_list(RETRY_STATE_FILE)


def _save_retry_state(states: list[dict]):

    _save_json_list(
        RETRY_STATE_FILE,
        states
    )


def get_retry_state(batch_id: str) -> dict:

    states = load_retry_state()

    for state in states:

        if state["batch_id"] == batch_id:
            return state.copy()

    return {
        "batch_id": batch_id,
        "attempts": 0,
        "next_retry_at": None,
        "last_error": None
    }


def update_retry_state(
    batch_id: str,
    attempts: int,
    next_retry_at: str,
    last_error: str
):

    if attempts < 0:
        raise ValueError("Retry attempts cannot be negative.")

    # Validate the timestamp before saving it.
    datetime.fromisoformat(next_retry_at)

    states = load_retry_state()

    new_state = {
        "batch_id": batch_id,
        "attempts": attempts,
        "next_retry_at": next_retry_at,
        "last_error": last_error
    }

    for index, state in enumerate(states):

        if state["batch_id"] == batch_id:

            states[index] = new_state
            break

    else:
        states.append(new_state)

    _save_retry_state(states)


def clear_retry_state(batch_id: str):

    states = load_retry_state()

    updated_states = [
        state
        for state in states
        if state["batch_id"] != batch_id
    ]

    _save_retry_state(updated_states)

def reconcile_retry_states(pending_batch_ids: set[str]) -> int:
    """
    Remove retry states that no longer have a pending batch.

    Returns the number of stale retry states removed.
    """
    states = load_retry_state()

    valid_states = [
        state
        for state in states
        if state["batch_id"] in pending_batch_ids
    ]

    removed_count = len(states) - len(valid_states)

    if removed_count:
        _save_retry_state(valid_states)

    return removed_count


def is_retry_due(batch_id: str) -> bool:

    state = get_retry_state(batch_id)

    next_retry_at = state["next_retry_at"]

    if next_retry_at is None:
        return True

    retry_time = datetime.fromisoformat(
        next_retry_at
    )

    if retry_time.tzinfo is None:
        retry_time = retry_time.replace(
            tzinfo=timezone.utc
        )

    return datetime.now(timezone.utc) >= retry_time


# ==========================================
# DEAD-LETTER QUEUE
# ==========================================

def load_dead_letter_batches() -> list[dict]:

    return _load_json_list(DEAD_LETTER_FILE)


def move_batch_to_dead_letter(
    batch: dict,
    reason: str,
    status_code: int | None = None
):

    batch_id = batch["batch_id"]

    dead_letters = load_dead_letter_batches()

    existing_ids = {
        item["batch"]["batch_id"]
        for item in dead_letters
    }

    # Save the rejected batch before removing it
    # from the pending queue.
    if batch_id not in existing_ids:

        dead_letters.append({
            "batch": batch,
            "reason": reason,
            "status_code": status_code,
            "failed_at": datetime.now(
                timezone.utc
            ).isoformat()
        })

        _save_json_list(
            DEAD_LETTER_FILE,
            dead_letters
        )

    # Remove from pending only after dead-letter
    # storage has succeeded.
    remove_pending_batch(batch_id)

    # Clear retry information.
    clear_retry_state(batch_id)

    print(
        f"Batch moved to dead-letter queue: {batch_id}"
    )
