
from sqlalchemy.orm import Session

from src.database.models import (
    WebsiteMonitor,
    WebsiteCheckResult
)
from datetime import datetime, timezone

def create_website_monitor(
    db: Session,
    customer_id: str,
    monitor_data: dict
):
    """Create a website monitor for an authenticated customer."""

    monitor = WebsiteMonitor(
        customer_id=customer_id,
        name=monitor_data["name"],
        url=str(monitor_data["url"]),
        check_interval_seconds=monitor_data["check_interval_seconds"],
        timeout_seconds=monitor_data["timeout_seconds"]
    )

    try:
        db.add(monitor)
        db.commit()
        db.refresh(monitor)

        return monitor

    except Exception:
        db.rollback()
        raise



def get_customer_website_monitors(
    db: Session,
    customer_id: str,
    include_inactive: bool = False
):
    """
    Retrieve website monitors belonging to a customer.

    By default, only active monitors are returned.
    Historical inactive monitors can be included when needed.
    """

    query = db.query(WebsiteMonitor).filter(
        WebsiteMonitor.customer_id == customer_id
    )

    if not include_inactive:
        query = query.filter(
            WebsiteMonitor.is_active.is_(True)
        )

    return query.order_by(
        WebsiteMonitor.created_at.desc()
    ).all()



def get_customer_website_monitor(
    db: Session,
    customer_id: str,
    monitor_id: str
):
    """Retrieve one website monitor owned by a customer."""

    return db.query(WebsiteMonitor).filter(
        WebsiteMonitor.monitor_id == monitor_id,
        WebsiteMonitor.customer_id == customer_id
    ).first()



def delete_website_monitor(
    db: Session,
    customer_id: str,
    monitor_id: str
):
    """
    Soft-delete a website monitor.

    Deactivate monitoring while preserving historical
    website check results.
    """

    monitor = get_customer_website_monitor(
        db=db,
        customer_id=customer_id,
        monitor_id=monitor_id
    )

    if monitor is None:
        return None

    try:
        monitor.is_active = False

        # Release any outstanding worker lease.
        monitor.lease_expires_at = None

        db.commit()
        db.refresh(monitor)

        return monitor

    except Exception:
        db.rollback()
        raise


def reactivate_website_monitor(
    db: Session,
    customer_id: str,
    monitor_id: str
):
    """
    Reactivate an existing inactive website monitor.

    Preserves its monitor ID and historical check results.
    """

    monitor = get_customer_website_monitor(
        db=db,
        customer_id=customer_id,
        monitor_id=monitor_id
    )

    if monitor is None:
        return None

    try:
        monitor.is_active = True

        # Make it eligible for the next worker scheduling cycle.
        monitor.next_check_at = datetime.now(timezone.utc)

        monitor.lease_expires_at = None

        db.commit()
        db.refresh(monitor)

        return monitor

    except Exception:
        db.rollback()
        raise
