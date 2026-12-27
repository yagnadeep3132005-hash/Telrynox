
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    AwareDatetime,
    FiniteFloat
)

from typing import Literal
from uuid import UUID

# ==========================================
# COMMON TELEMETRY RECORD
# ==========================================

class TelemetryRecord(BaseModel):

    model_config = ConfigDict(extra="forbid")

    # Time when the observation was collected.
    timestamp: AwareDatetime

    # Type of infrastructure producing the metric.
    source_type: Literal[
        "server",
        "website",
        "container",
        "cloud"
    ]

    # Unique identifier of the monitored resource.
    entity_id: str = Field(min_length=1, max_length=255)

    # Name of the observed metric.
    metric_name: str = Field(min_length=1, max_length=100)

    # Metric value must be a finite number.
    metric_value: FiniteFloat

    # Measurement unit.
    unit: str = Field(min_length=1, max_length=50)

    # Optional hostname associated with the resource.
    hostname: str | None = Field(
        default=None,
        max_length=255
    )

    # Additional resource metadata.
    tags: dict[str, str] = Field(default_factory=dict)


# ==========================================
# TELEMETRY BATCH REQUEST
# ==========================================

class TelemetryBatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    batch_id: UUID
    collector_id: str = Field(min_length=1, max_length=100)
    records: list[TelemetryRecord] = Field(min_length=1, max_length=1000)
