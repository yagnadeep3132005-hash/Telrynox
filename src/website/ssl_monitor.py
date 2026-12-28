
import asyncio
import socket
import ssl
from datetime import datetime, timezone
from urllib.parse import urlsplit

from src.website.security import (
    validate_website_url,
    resolve_public_addresses,
    UnsafeWebsiteURLError,
    WebsiteDNSResolutionError
)


async def check_ssl_certificate(
    url: str,
    timeout_seconds: int = 10
) -> dict:
    """
    Securely inspect an HTTPS website certificate.

    Resolves the hostname once, validates all returned
    addresses, and connects directly to a validated IP.

    TLS hostname and certificate verification remain enabled.
    """

    result = {
        "ssl_valid": None,
        "ssl_expiry_date": None,
        "ssl_error": None
    }

    if not 1 <= timeout_seconds <= 60:
        raise ValueError(
            "Timeout must be between 1 and 60 seconds."
        )

    try:
        validated_url = await asyncio.to_thread(
            validate_website_url,
            url
        )

        parsed = urlsplit(validated_url)

        if parsed.scheme != "https":
            return result

        hostname = parsed.hostname
        port = parsed.port or 443

        # Resolve once and validate every returned address.
        addresses = await asyncio.to_thread(
            resolve_public_addresses,
            hostname,
            port
        )

        context = ssl.create_default_context()

        def inspect_certificate():

            last_error = None

            for address in addresses:

                try:
                    with socket.create_connection(
                        (address, port),
                        timeout=timeout_seconds
                    ) as raw_socket:

                        with context.wrap_socket(
                            raw_socket,
                            server_hostname=hostname
                        ) as tls_socket:

                            certificate = (
                                tls_socket.getpeercert()
                            )

                            if not certificate:
                                raise ssl.SSLError(
                                    "Peer certificate unavailable."
                                )

                            expiry_timestamp = (
                                ssl.cert_time_to_seconds(
                                    certificate["notAfter"]
                                )
                            )

                            expiry_date = datetime.fromtimestamp(
                                expiry_timestamp,
                                tz=timezone.utc
                            )

                            return expiry_date

                except (OSError, ssl.SSLError) as exc:
                    last_error = exc

            if last_error is not None:
                raise last_error

            raise OSError(
                "Could not connect to a validated website IP."
            )

        expiry_date = await asyncio.to_thread(
            inspect_certificate
        )

        result["ssl_valid"] = True
        result["ssl_expiry_date"] = expiry_date

    except WebsiteDNSResolutionError:
        result["ssl_error"] = (
            "Website hostname could not be resolved."
        )

    except UnsafeWebsiteURLError as exc:
        result["ssl_error"] = str(exc)

    except ssl.SSLCertVerificationError:
        result["ssl_valid"] = False
        result["ssl_error"] = (
            "SSL certificate verification failed."
        )

    except ssl.SSLError:
        result["ssl_valid"] = False
        result["ssl_error"] = (
            "SSL certificate or TLS connection error."
        )

    except (TimeoutError, socket.timeout):
        result["ssl_error"] = (
            "SSL connection timed out."
        )

    except OSError:
        result["ssl_error"] = (
            "Could not establish a secure connection."
        )

    except Exception:
        result["ssl_error"] = (
            "Unexpected SSL monitoring error."
        )

    return result
