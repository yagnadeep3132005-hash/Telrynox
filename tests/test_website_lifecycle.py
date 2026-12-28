
from datetime import datetime, timezone
from uuid import uuid4

from src.database.models import WebsiteMonitor, WebsiteCheckResult
from src.website.crud import delete_website_monitor


from datetime import datetime, timezone

from src.website.crud import reactivate_website_monitor

def test_soft_delete_preserves_website_check_history(db_session):

    customer_id = "dev-customer-001"

    # Generate a unique URL to avoid the existing
    # customer + URL database uniqueness constraint.
    unique_url = f"https://soft-delete-{uuid4().hex}.example.com"

    monitor = WebsiteMonitor(
        customer_id=customer_id,
        name="Soft Delete Lifecycle Test",
        url=unique_url,
        check_interval_seconds=60,
        timeout_seconds=10,
        is_active=True
    )

    db_session.add(monitor)
    db_session.commit()
    db_session.refresh(monitor)

    monitor_id = monitor.monitor_id

    # Create one historical website check.
    history = WebsiteCheckResult(
        monitor_id=monitor_id,
        customer_id=customer_id,
        checked_at=datetime.now(timezone.utc),
        is_available=True,
        http_status_code=200,
        response_time_ms=125.5,
        ssl_valid=True,
        ssl_status="HEALTHY"
    )

    db_session.add(history)
    db_session.commit()

    history_id = history.id

    # Soft-delete the monitor.
    deleted_monitor = delete_website_monitor(
        db=db_session,
        customer_id=customer_id,
        monitor_id=monitor_id
    )

    assert deleted_monitor is not None
    assert deleted_monitor.is_active is False

    # Verify monitor still exists.
    stored_monitor = (
        db_session.query(WebsiteMonitor)
        .filter(
            WebsiteMonitor.monitor_id == monitor_id,
            WebsiteMonitor.customer_id == customer_id
        )
        .first()
    )

    assert stored_monitor is not None
    assert stored_monitor.is_active is False

    # Verify historical check still exists.
    stored_history = (
        db_session.query(WebsiteCheckResult)
        .filter(
            WebsiteCheckResult.id == history_id,
            WebsiteCheckResult.monitor_id == monitor_id,
            WebsiteCheckResult.customer_id == customer_id
        )
        .first()
    )

    assert stored_history is not None
    assert stored_history.is_available is True
    assert stored_history.http_status_code == 200
    assert stored_history.response_time_ms == 125.5


from src.website.scheduler_store import claim_due_monitors


def test_worker_does_not_claim_inactive_monitor(db_session):

    customer_id = "dev-customer-001"

    monitor = WebsiteMonitor(
        customer_id=customer_id,
        name="Inactive Worker Test",
        url=f"https://inactive-{uuid4().hex}.example.com",
        check_interval_seconds=60,
        timeout_seconds=10,
        is_active=False
    )

    db_session.add(monitor)
    db_session.commit()
    db_session.refresh(monitor)

    monitor_id = monitor.monitor_id

    # Ask the worker to claim due monitors for this customer.
    claimed_monitors = claim_due_monitors(
        batch_size=10,
        customer_id=customer_id
    )

    claimed_monitor_ids = {
        item["monitor_id"]
        for item in claimed_monitors
    }

    # The inactive monitor must never be claimed.
    assert monitor_id not in claimed_monitor_ids

def test_reactivate_website_monitor_preserves_history(db_session):

    customer_id = "dev-customer-001"

    monitor = WebsiteMonitor(
        customer_id=customer_id,
        name="Reactivation Lifecycle Test",
        url=f"https://reactivate-{uuid4().hex}.example.com",
        check_interval_seconds=60,
        timeout_seconds=10,
        is_active=False
    )

    db_session.add(monitor)
    db_session.commit()
    db_session.refresh(monitor)

    monitor_id = monitor.monitor_id

    # Create historical monitoring data.
    history = WebsiteCheckResult(
        monitor_id=monitor_id,
        customer_id=customer_id,
        checked_at=datetime.now(timezone.utc),
        is_available=True,
        http_status_code=200,
        response_time_ms=120.0,
        ssl_valid=True,
        ssl_status="HEALTHY"
    )

    db_session.add(history)
    db_session.commit()

    history_id = history.id

    # Reactivate the existing monitor.
    reactivated = reactivate_website_monitor(
        db=db_session,
        customer_id=customer_id,
        monitor_id=monitor_id
    )

    assert reactivated is not None
    assert reactivated.is_active is True

    # The original monitor ID must remain unchanged.
    assert reactivated.monitor_id == monitor_id

    # Monitor must be eligible for the next scheduling cycle.
    assert reactivated.next_check_at <= datetime.now(timezone.utc)

    # Historical check must still exist.
    stored_history = (
        db_session.query(WebsiteCheckResult)
        .filter(
            WebsiteCheckResult.id == history_id,
            WebsiteCheckResult.monitor_id == monitor_id
        )
        .first()
    )

    assert stored_history is not None
    assert stored_history.http_status_code == 200
    assert stored_history.ssl_status == "HEALTHY"
