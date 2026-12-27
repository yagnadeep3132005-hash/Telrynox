
import pytest

from sqlalchemy.orm import sessionmaker

from src.api.main import app
from src.database.connection import engine, get_db


@pytest.fixture
def sample_telemetry_record():
    return {
        "timestamp": "2026-12-27T12:00:00Z",
        "source_type": "server",
        "entity_id": "test-server-001",
        "metric_name": "cpu_usage",
        "metric_value": 45.5,
        "unit": "percent",
        "hostname": "test-server",
        "tags": {
            "environment": "testing"
        }
    }


# --------------------------------------------------
# Database transaction isolation
# --------------------------------------------------

@pytest.fixture(autouse=True)
def db_session():

    connection = engine.connect()

    # Outer transaction: all test changes will be rolled back.
    transaction = connection.begin()

    TestingSessionLocal = sessionmaker(
        bind=connection,
        autoflush=False,
        autocommit=False,
        join_transaction_mode="create_savepoint"
    )

    db = TestingSessionLocal()

    # FastAPI requests use the same test connection.
    def override_get_db():
        request_db = TestingSessionLocal()

        try:
            yield request_db
        finally:
            request_db.close()

    app.dependency_overrides[get_db] = override_get_db

    try:
        yield db

    finally:
        app.dependency_overrides.pop(get_db, None)

        db.close()

        if transaction.is_active:
            transaction.rollback()

        connection.close()