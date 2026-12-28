
import math

from datetime import datetime, timezone


def classify_ssl_expiry(
    expiry_date: datetime | None,
    now: datetime | None = None
) -> dict:
    """
    Classify an SSL certificate based on its expiry date.

    Categories:
    - HEALTHY: More than 30 days remaining
    - WARNING: 8–30 days remaining
    - CRITICAL: 1–7 days remaining
    - EXPIRED: Certificate has expired
    - UNKNOWN: Expiry date unavailable
    """

    if expiry_date is None:
        return {
            "ssl_status": "UNKNOWN",
            "days_remaining": None
        }

    if expiry_date.tzinfo is None:
        raise ValueError(
            "SSL expiry date must be timezone-aware."
        )

    if now is None:
        now = datetime.now(timezone.utc)

    if now.tzinfo is None:
        raise ValueError(
            "Current time must be timezone-aware."
        )

    remaining_seconds = (
        expiry_date - now
    ).total_seconds()

    if remaining_seconds <= 0:
        return {
            "ssl_status": "EXPIRED",
            "days_remaining": 0
        }

    days_remaining = math.ceil(
        remaining_seconds / 86400
    )

    if days_remaining > 30:
        status = "HEALTHY"

    elif days_remaining >= 8:
        status = "WARNING"

    else:
        status = "CRITICAL"

    return {
        "ssl_status": status,
        "days_remaining": days_remaining
    }
