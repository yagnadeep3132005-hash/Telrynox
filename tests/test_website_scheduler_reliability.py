
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from src.database.connection import SessionLocal
from src.database.models import Customer, WebsiteMonitor
from src.website.scheduler_store import claim_due_monitors
from src.database.models import WebsiteCheckResult
from src.website.scheduler_store import save_check_result

def test_two_workers_cannot_claim_same_monitor():

    customer_id = f"concurrency-{uuid4()}"
    monitor_id = str(uuid4())

    db = SessionLocal()

    try:
        # Create a dedicated customer.
        customer = Customer(
            customer_id=customer_id,
            name="Concurrency Test Customer"
        )

        db.add(customer)
        db.commit()

        # Create one due website monitor.
        monitor = WebsiteMonitor(
            monitor_id=monitor_id,
            customer_id=customer_id,
            name="Concurrency Test Website",
            url=f"https://{uuid4().hex}.example.com",
            check_interval_seconds=60,
            timeout_seconds=10,
            is_active=True,
            next_check_at=(
                datetime.now(timezone.utc) - timedelta(minutes=1)
            ),
            lease_expires_at=None
        )

        db.add(monitor)
        db.commit()

        # Two independent workers attempt to claim simultaneously.
        def worker_claim():
            return claim_due_monitors(
                batch_size=1,
                customer_id=customer_id
            )

        with ThreadPoolExecutor(max_workers=2) as executor:
            future_a = executor.submit(worker_claim)
            future_b = executor.submit(worker_claim)

            result_a = future_a.result()
            result_b = future_b.result()

        claimed_ids = [
            item["monitor_id"]
            for batch in (result_a, result_b)
            for item in batch
        ]

        # Exactly one worker must claim the monitor.
        assert claimed_ids.count(monitor_id) == 1

        print("PASS: Only one worker claimed the monitor")

    finally:
        db.query(WebsiteMonitor).filter(
            WebsiteMonitor.monitor_id == monitor_id
        ).delete(synchronize_session=False)

        db.query(Customer).filter(
            Customer.customer_id == customer_id
        ).delete(synchronize_session=False)

        db.commit()
        db.close()


def test_database_save_failure_rolls_back_result():

    customer_id = f"db-failure-{uuid4()}"
    monitor_id = str(uuid4())

    db = SessionLocal()

    try:
        customer = Customer(
            customer_id=customer_id,
            name="Database Failure Test Customer"
        )

        db.add(customer)
        db.commit()

        monitor = WebsiteMonitor(
            monitor_id=monitor_id,
            customer_id=customer_id,
            name="Database Failure Test",
            url=f"https://{uuid4().hex}.example.com",
            check_interval_seconds=60,
            timeout_seconds=10,
            is_active=True,
            next_check_at=(
                datetime.now(timezone.utc) - timedelta(minutes=1)
            ),
            lease_expires_at=(
                datetime.now(timezone.utc) + timedelta(seconds=70)
            )
        )

        db.add(monitor)
        db.commit()

        invalid_result = {
            "is_available": None,
            "http_status_code": 200,
            "response_time_ms": 100,
        }

        import pytest
        from sqlalchemy.exc import SQLAlchemyError

        with pytest.raises(SQLAlchemyError):
            save_check_result(
                monitor_id,
                customer_id,
                invalid_result
            )

        # No result should have been persisted.
        result_count = (
            db.query(WebsiteCheckResult)
            .filter(
                WebsiteCheckResult.monitor_id == monitor_id,
                WebsiteCheckResult.customer_id == customer_id
            )
            .count()
        )

        assert result_count == 0

        print("PASS: Invalid database result rejected")
        print("PASS: Failed transaction did not persist a result")

    finally:
        db.query(WebsiteCheckResult).filter(
            WebsiteCheckResult.monitor_id == monitor_id
        ).delete(synchronize_session=False)

        db.query(WebsiteMonitor).filter(
            WebsiteMonitor.monitor_id == monitor_id
        ).delete(synchronize_session=False)

        db.query(Customer).filter(
            Customer.customer_id == customer_id
        ).delete(synchronize_session=False)

        db.commit()
        db.close()


def test_monitor_can_be_reclaimed_after_failed_save_and_lease_expiry():

    customer_id = f"retry-{uuid4()}"
    monitor_id = str(uuid4())

    db = SessionLocal()

    try:
        customer = Customer(
            customer_id=customer_id,
            name="Retry Test Customer"
        )

        db.add(customer)
        db.commit()

        monitor = WebsiteMonitor(
            monitor_id=monitor_id,
            customer_id=customer_id,
            name="Retry Test Monitor",
            url=f"https://{uuid4().hex}.example.com",
            check_interval_seconds=60,
            timeout_seconds=10,
            is_active=True,
            next_check_at=(
                datetime.now(timezone.utc) - timedelta(minutes=1)
            ),
            lease_expires_at=None
        )

        db.add(monitor)
        db.commit()

        # First worker claims the monitor.
        first_claim = claim_due_monitors(
            batch_size=1,
            customer_id=customer_id
        )

        assert len(first_claim) == 1
        assert first_claim[0]["monitor_id"] == monitor_id

        # Simulate a failed database save.
        import pytest
        from sqlalchemy.exc import SQLAlchemyError

        with pytest.raises(SQLAlchemyError):
            save_check_result(
                monitor_id,
                customer_id,
                {
                    "is_available": None,
                    "http_status_code": 200,
                    "response_time_ms": 100
                }
            )

        # Confirm the lease is still assigned.
        db.expire_all()

        current_monitor = db.query(WebsiteMonitor).filter(
            WebsiteMonitor.monitor_id == monitor_id
        ).one()

        assert current_monitor.lease_expires_at is not None

        # Simulate the passage of time beyond the lease.
        current_monitor.lease_expires_at = (
            datetime.now(timezone.utc) - timedelta(seconds=1)
        )

        db.commit()

        # A second worker should now be able to reclaim it.
        second_claim = claim_due_monitors(
            batch_size=1,
            customer_id=customer_id
        )

        assert len(second_claim) == 1
        assert second_claim[0]["monitor_id"] == monitor_id

        print("PASS: Failed save left no partial result")
        print("PASS: Expired lease allowed monitor recovery")
        print("PASS: Monitor successfully reclaimed")

    finally:
        db.query(WebsiteCheckResult).filter(
            WebsiteCheckResult.monitor_id == monitor_id
        ).delete(synchronize_session=False)

        db.query(WebsiteMonitor).filter(
            WebsiteMonitor.monitor_id == monitor_id
        ).delete(synchronize_session=False)

        db.query(Customer).filter(
            Customer.customer_id == customer_id
        ).delete(synchronize_session=False)

        db.commit()
        db.close()
