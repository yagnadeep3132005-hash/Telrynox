
import sys
from pathlib import Path

# Add the project root to Python's import path
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import func
from src.database.connection import SessionLocal
from src.database import models


CUSTOMER_ID = "dev-customer-001"
COLLECTOR_ID = "windows-server-collector-001"
TEST_ENTITY_ID = "automated-test-server-001"

db = SessionLocal()

try:
    # --------------------------------------------------
    # 1. Count telemetry records for this customer
    #    and collector
    # --------------------------------------------------

    total_records = db.query(
        func.count(models.TelemetryMetric.id)
    ).filter(
        models.TelemetryMetric.customer_id == CUSTOMER_ID,
        models.TelemetryMetric.collector_id == COLLECTOR_ID
    ).scalar()

    # --------------------------------------------------
    # 2. Retrieve collector information
    # --------------------------------------------------

    collector = db.query(
        models.Collector
    ).filter(
        models.Collector.collector_id == COLLECTOR_ID
    ).first()

    print("\nTELRYNOX DATABASE VERIFICATION")
    print("=" * 50)

    print("Customer ID:", CUSTOMER_ID)
    print("Collector ID:", COLLECTOR_ID)
    print("Total records:", total_records)

    if collector:
        print("Collector active:", collector.is_active)
        print("Last seen:", collector.last_seen_at)
    else:
        print("Collector found: NO")

    # --------------------------------------------------
    # 3. Display the latest 10 telemetry records
    # --------------------------------------------------

    latest_records = db.query(
        models.TelemetryMetric
    ).filter(
        models.TelemetryMetric.customer_id == CUSTOMER_ID,
        models.TelemetryMetric.collector_id == COLLECTOR_ID
    ).order_by(
        models.TelemetryMetric.id.desc()
    ).limit(10).all()

    print("\nLATEST 10 TELEMETRY RECORDS")
    print("-" * 50)

    if latest_records:
        for record in latest_records:
            print(
                f"ID: {record.id} | "
                f"Entity: {record.entity_id} | "
                f"Metric: {record.metric_name} | "
                f"Value: {record.metric_value} {record.unit}"
            )
    else:
        print("No telemetry records found.")

    # --------------------------------------------------
    # 4. Verify the automated API ingestion test record
    # --------------------------------------------------

    test_record = db.query(
        models.TelemetryMetric
    ).filter(
        models.TelemetryMetric.customer_id == CUSTOMER_ID,
        models.TelemetryMetric.collector_id == COLLECTOR_ID,
        models.TelemetryMetric.entity_id == TEST_ENTITY_ID
    ).order_by(
        models.TelemetryMetric.id.desc()
    ).first()

    print("\nAUTOMATED INGESTION TEST VERIFICATION")
    print("-" * 50)

    if test_record:
        print("Record found: YES")
        print("Telemetry ID:", test_record.id)
        print("Customer ID:", test_record.customer_id)
        print("Collector ID:", test_record.collector_id)
        print("Entity ID:", test_record.entity_id)
        print("Metric:", test_record.metric_name)
        print("Value:", test_record.metric_value)
        print("Unit:", test_record.unit)

        print("\nVERIFICATION RESULT: SUCCESS")

    else:
        print("Record found: NO")
        print(
            "Run the successful telemetry ingestion "
            "API test first."
        )

        print("\nVERIFICATION RESULT: FAILED")

finally:
    db.close()
