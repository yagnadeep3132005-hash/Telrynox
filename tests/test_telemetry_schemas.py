
import pytest

from pydantic import ValidationError

from src.telemetry.schemas import (
    TelemetryRecord,
    TelemetryBatchRequest
)


def test_valid_telemetry_record(sample_telemetry_record):

    record = TelemetryRecord(**sample_telemetry_record)

    assert record.source_type == "server"
    assert record.metric_name == "cpu_usage"
    assert record.metric_value == 45.5


def test_invalid_source_type(sample_telemetry_record):

    sample_telemetry_record["source_type"] = "unknown"

    with pytest.raises(ValidationError):
        TelemetryRecord(**sample_telemetry_record)


def test_nan_metric_value_rejected(sample_telemetry_record):

    sample_telemetry_record["metric_value"] = float("nan")

    with pytest.raises(ValidationError):
        TelemetryRecord(**sample_telemetry_record)


def test_extra_fields_rejected(sample_telemetry_record):

    sample_telemetry_record["unexpected_field"] = "not_allowed"

    with pytest.raises(ValidationError):
        TelemetryRecord(**sample_telemetry_record)


def test_empty_batch_rejected():

    with pytest.raises(ValidationError):
        TelemetryBatchRequest(
            collector_id="test-collector",
            records=[]
        )


def test_missing_required_field_rejected(sample_telemetry_record):

    del sample_telemetry_record["metric_name"]

    with pytest.raises(ValidationError):
        TelemetryRecord(**sample_telemetry_record)


def test_infinite_metric_value_rejected(sample_telemetry_record):

    sample_telemetry_record["metric_value"] = float("inf")

    with pytest.raises(ValidationError):
        TelemetryRecord(**sample_telemetry_record)


def test_batch_over_1000_records_rejected(sample_telemetry_record):

    records = [
        sample_telemetry_record.copy()
        for _ in range(1001)
    ]

    with pytest.raises(ValidationError):
        TelemetryBatchRequest(
            collector_id="test-collector",
            records=records
        )
