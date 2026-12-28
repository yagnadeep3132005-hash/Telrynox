
import asyncio
import socket
import time

import aiohttp

from src.website.security import WebsiteDNSResolutionError
from src.website.http_client import (
    create_secure_session,
    secure_website_request
)
from src.website.ssl_status import classify_ssl_expiry
from src.website.ssl_monitor import check_ssl_certificate


async def check_website(
    url: str,
    timeout_seconds: int = 10
) -> dict:
    """
    Perform independent HTTP and SSL monitoring.

    Availability policy:
    - HTTP 200–399: Available
    - HTTP 400–599: Unavailable
    - Connection failures: Unavailable

    HTTP response time is measured independently
    from SSL certificate inspection.
    """

    if not 1 <= timeout_seconds <= 60:
        raise ValueError(
            "Timeout must be between 1 and 60 seconds."
        )

    result = {
        "is_available": False,
        "http_status_code": None,
        "response_time_ms": None,
        "ssl_valid": None,
        "ssl_expiry_date": None,
        "ssl_status": None,
        "days_remaining": None,
        "ssl_error": None,
        "error_message": None,
        "error_type": None
    }

    # ==============================================
    # 1. INDEPENDENT HTTP MONITORING
    # ==============================================

    http_start_time = time.perf_counter()

    try:
        timeout = aiohttp.ClientTimeout(
            total=timeout_seconds,
            connect=timeout_seconds,
            sock_connect=timeout_seconds,
            sock_read=timeout_seconds
        )

        async with create_secure_session() as session:

            async with secure_website_request(
                session,
                url,
                timeout=timeout
            ) as response:

                result["http_status_code"] = response.status

                result["is_available"] = (
                    200 <= response.status < 400
                )

                if not result["is_available"]:
                    result["error_type"] = "HTTP_ERROR"
                    result["error_message"] = (
                        f"HTTP status {response.status}"
                    )

    except WebsiteDNSResolutionError as exc:
        result["error_type"] = "DNS_ERROR"
        result["error_message"] = str(exc)

    except asyncio.TimeoutError:
        result["error_type"] = "TIMEOUT"
        result["error_message"] = (
            "Website request timed out."
        )

    except aiohttp.ClientSSLError:
        result["error_type"] = "SSL_ERROR"
        result["error_message"] = (
            "SSL certificate or TLS connection validation failed."
        )

    except aiohttp.ClientConnectorCertificateError:
        result["error_type"] = "SSL_ERROR"
        result["error_message"] = (
            "Website SSL certificate validation failed."
        )

    except aiohttp.ClientConnectorError as exc:

        os_error = exc.os_error

        if (
            isinstance(os_error, socket.gaierror)
            or (
                isinstance(os_error, OSError)
                and os_error.errno == socket.EAI_NONAME
            )
        ):
            result["error_type"] = "DNS_ERROR"
            result["error_message"] = (
                "Hostname could not be resolved."
            )

        else:
            result["error_type"] = "CONNECTION_ERROR"
            result["error_message"] = (
                "Could not establish a connection to the website."
            )

    except aiohttp.ClientConnectionError:
        result["error_type"] = "CONNECTION_ERROR"
        result["error_message"] = (
            "Website connection was interrupted."
        )

    except ValueError as exc:
        result["error_type"] = "VALIDATION_ERROR"
        result["error_message"] = str(exc)

    except Exception:
        result["error_type"] = "UNKNOWN_ERROR"
        result["error_message"] = (
            "Unexpected error during HTTP monitoring."
        )

    finally:
        elapsed = time.perf_counter() - http_start_time

        result["response_time_ms"] = round(
            elapsed * 1000,
            2
        )

    # ==============================================
    # 2. INDEPENDENT SSL CERTIFICATE MONITORING
    # ==============================================

    if url.lower().startswith("https://"):

        try:
            ssl_result = await check_ssl_certificate(
                url=url,
                timeout_seconds=timeout_seconds
            )

            result["ssl_valid"] = ssl_result["ssl_valid"]

            result["ssl_expiry_date"] = (
                ssl_result["ssl_expiry_date"]
            )

            result["ssl_error"] = ssl_result["ssl_error"]

            ssl_classification = classify_ssl_expiry(
                expiry_date=ssl_result["ssl_expiry_date"]
            )

            result["ssl_status"] = (
                ssl_classification["ssl_status"]
            )

            result["days_remaining"] = (
                ssl_classification["days_remaining"]
            )

            # Preserve an existing HTTP error.
            # Only assign SSL_ERROR if no earlier error exists.
            if (
                ssl_result["ssl_valid"] is False
                and result["error_type"] is None
            ):
                result["error_type"] = "SSL_ERROR"
                result["error_message"] = (
                    ssl_result["ssl_error"]
                )

        except Exception:
            # An unexpected SSL inspection failure must not
            # erase or replace the HTTP monitoring result.
            result["ssl_error"] = (
                "Unexpected error during SSL inspection."
            )

    return result
