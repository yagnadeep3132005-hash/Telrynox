from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from src.database.connection import SessionLocal
from src.database.models import (
    WebsiteMonitor,
    WebsiteCheckResult
)


def claim_due_monitors(
    batch_size: int = 10,
    customer_id: str | None = None
) -> list[dict]:
    """
    Atomically claim due website monitors.

    An optional customer_id limits claims to one tenant.
    Production workers can omit it to process all tenants.
    """

    if not 1 <= batch_size <= 100:
        raise ValueError("Batch size must be between 1 and 100.")

    now = datetime.now(timezone.utc)

    db: Session = SessionLocal()

    try:
        query = (
            db.query(WebsiteMonitor)
            .filter(
                WebsiteMonitor.is_active.is_(True),
                WebsiteMonitor.next_check_at <= now,
                (
                    WebsiteMonitor.lease_expires_at.is_(None)
                    | (WebsiteMonitor.lease_expires_at <= now)
                )
            )
        )

        # Optional tenant isolation for targeted operations.
        if customer_id is not None:
            query = query.filter(
                WebsiteMonitor.customer_id == customer_id
            )

        monitors = (
            query
            .order_by(WebsiteMonitor.next_check_at.asc())
            .with_for_update(skip_locked=True)
            .limit(batch_size)
            .all()
        )

        claimed = []

        for monitor in monitors:

            lease_duration = monitor.timeout_seconds + 60

            monitor.lease_expires_at = (
                now + timedelta(seconds=lease_duration)
            )

            claimed.append({
                "monitor_id": monitor.monitor_id,
                "customer_id": monitor.customer_id,
                "name": monitor.name,
                "url": monitor.url,
                "check_interval_seconds": (
                    monitor.check_interval_seconds
                ),
                "timeout_seconds": monitor.timeout_seconds
            })

        db.commit()

        return claimed

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()

def save_check_result(
    monitor_id: str,
    customer_id: str,
    result: dict,
) -> bool:
    """
    Save a website check result and release its worker lease.

    Returns False if the monitor no longer exists or
    is no longer active.
    """

    db: Session = SessionLocal()

    try:
        monitor = (
            db.query(WebsiteMonitor)
            .filter(
                WebsiteMonitor.monitor_id == monitor_id,
                WebsiteMonitor.customer_id == customer_id,
                WebsiteMonitor.is_active.is_(True)
            )
            .with_for_update()
            .first()
        )

        if monitor is None:
            db.rollback()
            return False

        checked_at = datetime.now(timezone.utc)

        check_result = WebsiteCheckResult(
            monitor_id=monitor_id,
            customer_id=customer_id,
            checked_at=checked_at,
            is_available=result["is_available"],
            http_status_code=result["http_status_code"],
            response_time_ms=result["response_time_ms"],
            ssl_valid=result.get("ssl_valid"),
            ssl_expiry_date=result.get("ssl_expiry_date"),
            ssl_status=result.get("ssl_status"),
            error_message=result.get("error_message"),
            error_type=result.get("error_type")
        )

        db.add(check_result)

        monitor.next_check_at = (
            checked_at
            + timedelta(
                seconds=monitor.check_interval_seconds
            )
        )

        monitor.lease_expires_at = None

        db.commit()

        return True

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()