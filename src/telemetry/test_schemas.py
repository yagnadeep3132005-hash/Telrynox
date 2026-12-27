
from pydantic import ValidationError

from src.telemetry.schemas import TelemetryRecord


# TEST 1: Valid server telemetry

server_data = {
    "timestamp": "2026-12-26T10:30:00+00:00",
    "source_type": "server",
    "entity_id": "server_001",
    "metric_name": "cpu_usage",
    "metric_value": 87.5,
    "unit": "percent",
    "hostname": "server-001",
    "tags": {
        "environment": "production"
    }
}

record = TelemetryRecord(**server_data)

print("VALID SERVER TELEMETRY:")
print(record.model_dump())


# TEST 2: Valid website telemetry

website_data = {
    "timestamp": "2026-12-26T10:30:00+00:00",
    "source_type": "website",
    "entity_id": "website_001",
    "metric_name": "response_time",
    "metric_value": 850,
    "unit": "milliseconds",
    "hostname": "example.com"
}

website_record = TelemetryRecord(**website_data)

print("\nVALID WEBSITE TELEMETRY:")
print(website_record.model_dump())


# TEST 3: Invalid source type

invalid_data = {
    "timestamp": "2026-12-26T10:30:00+00:00",
    "source_type": "mobile",
    "entity_id": "device_001",
    "metric_name": "cpu_usage",
    "metric_value": 45,
    "unit": "percent"
}

try:
    TelemetryRecord(**invalid_data)

except ValidationError as error:
    print("\nINVALID DATA:")
    print(error)
