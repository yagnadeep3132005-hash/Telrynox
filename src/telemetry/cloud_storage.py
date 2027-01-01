
import csv
import json
import os

from pathlib import Path
from datetime import datetime, timezone

from src.telemetry.schemas import TelemetryRecord


class CloudTelemetryStorage:
    """Independent persistent storage for cloud telemetry."""

    def __init__(self, telemetry_dir=None):
        project_root = Path(__file__).resolve().parents[2]

        if telemetry_dir is None:
            telemetry_dir = os.getenv(
                "TELRYNOX_CLOUD_TELEMETRY_DIR",
                str(project_root / "data" / "telemetry_cloud"),
            )

        self.telemetry_dir = Path(telemetry_dir)

        self.telemetry_file = (
            self.telemetry_dir / "cloud_telemetry.csv"
        )

        self.pending_queue_file = (
            self.telemetry_dir / "pending_batches.json"
        )

        self.retry_state_file = (
            self.telemetry_dir / "retry_state.json"
        )

        self.dead_letter_file = (
            self.telemetry_dir / "dead_letter_batches.json"
        )

    def _load_json_list(self, file_path):
        self.telemetry_dir.mkdir(parents=True, exist_ok=True)

        if not file_path.exists():
            return []

        with open(file_path, "r", encoding="utf-8") as file:
            data = json.load(file)

        if not isinstance(data, list):
            raise ValueError(
                f"{file_path.name} must contain a JSON list."
            )

        return data

    def _save_json_list(self, file_path, data):
        self.telemetry_dir.mkdir(parents=True, exist_ok=True)

        temporary_file = file_path.with_suffix(
            file_path.suffix + ".tmp"
        )

        with open(temporary_file, "w", encoding="utf-8") as file:
            json.dump(data, file, indent=4)
            file.flush()
            os.fsync(file.fileno())

        temporary_file.replace(file_path)

    def save_telemetry(self, records: list[TelemetryRecord]):
        self.telemetry_dir.mkdir(parents=True, exist_ok=True)

        file_exists = self.telemetry_file.exists()

        with open(
            self.telemetry_file,
            "a",
            newline="",
            encoding="utf-8",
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
                    "tags",
                ],
            )

            if not file_exists:
                writer.writeheader()

            for record in records:
                writer.writerow(record.model_dump(mode="json"))

            file.flush()
            os.fsync(file.fileno())

    def load_pending_batches(self):
        return self._load_json_list(self.pending_queue_file)

    def enqueue_pending_batch(self, batch):
        batches = self.load_pending_batches()

        existing_ids = {
            item["batch_id"] for item in batches
        }

        if batch["batch_id"] in existing_ids:
            return

        batches.append(batch)
        self._save_json_list(self.pending_queue_file, batches)

    def remove_pending_batch(self, batch_id):
        batches = self.load_pending_batches()

        updated = [
            batch for batch in batches
            if batch["batch_id"] != batch_id
        ]

        self._save_json_list(self.pending_queue_file, updated)

    def load_retry_state(self):
        return self._load_json_list(self.retry_state_file)

    def get_retry_state(self, batch_id):
        for state in self.load_retry_state():
            if state["batch_id"] == batch_id:
                return state.copy()

        return {
            "batch_id": batch_id,
            "attempts": 0,
            "next_retry_at": None,
            "last_error": None,
        }

    def update_retry_state(
        self,
        batch_id,
        attempts,
        next_retry_at,
        last_error,
    ):
        if attempts < 0:
            raise ValueError("Retry attempts cannot be negative.")

        datetime.fromisoformat(next_retry_at)

        states = self.load_retry_state()

        new_state = {
            "batch_id": batch_id,
            "attempts": attempts,
            "next_retry_at": next_retry_at,
            "last_error": last_error,
        }

        for index, state in enumerate(states):
            if state["batch_id"] == batch_id:
                states[index] = new_state
                break
        else:
            states.append(new_state)

        self._save_json_list(self.retry_state_file, states)

    def clear_retry_state(self, batch_id):
        states = [
            state for state in self.load_retry_state()
            if state["batch_id"] != batch_id
        ]

        self._save_json_list(self.retry_state_file, states)

    def reconcile_retry_states(self, pending_batch_ids):
        states = self.load_retry_state()

        valid_states = [
            state for state in states
            if state["batch_id"] in pending_batch_ids
        ]

        removed_count = len(states) - len(valid_states)

        if removed_count:
            self._save_json_list(self.retry_state_file, valid_states)

        return removed_count

    def is_retry_due(self, batch_id):
        state = self.get_retry_state(batch_id)
        next_retry_at = state["next_retry_at"]

        if next_retry_at is None:
            return True

        retry_time = datetime.fromisoformat(next_retry_at)

        if retry_time.tzinfo is None:
            retry_time = retry_time.replace(tzinfo=timezone.utc)

        return datetime.now(timezone.utc) >= retry_time

    def load_dead_letter_batches(self):
        return self._load_json_list(self.dead_letter_file)

    def move_batch_to_dead_letter(
        self,
        batch,
        reason,
        status_code=None,
    ):
        batch_id = batch["batch_id"]
        dead_letters = self.load_dead_letter_batches()

        existing_ids = {
            item["batch"]["batch_id"]
            for item in dead_letters
        }

        if batch_id not in existing_ids:
            dead_letters.append({
                "batch": batch,
                "reason": reason,
                "status_code": status_code,
                "failed_at": datetime.now(timezone.utc).isoformat(),
            })

            self._save_json_list(
                self.dead_letter_file,
                dead_letters,
            )

        self.remove_pending_batch(batch_id)
        self.clear_retry_state(batch_id)
