
from datetime import datetime, timezone

from src.telemetry.schemas import TelemetryRecord
from src.telemetry.telemetry_storage import save_telemetry


sample_records = [

    TelemetryRecord(
        timestamp=datetime.now(timezone.utc),
        source_type="server",
        entity_id="server_test",
        metric_name="cpu_usage",
        metric_value=45.5,
        unit="percent"
    ),

    TelemetryRecord(
        timestamp=datetime.now(timezone.utc),
        source_type="server",
        entity_id="server_test",
        metric_name="memory_usage",
        metric_value=72.0,
        unit="percent"
    )

]

save_telemetry(sample_records)
