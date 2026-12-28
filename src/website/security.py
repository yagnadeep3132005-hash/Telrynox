
import ipaddress
import socket

from urllib.parse import urlsplit, urlunsplit


class UnsafeWebsiteURLError(ValueError):
    """Raised when a website URL is unsafe to monitor."""


class WebsiteDNSResolutionError(Exception):
    """Raised when a website hostname cannot be resolved."""


def validate_ip_address(address: str) -> str:
    """
    Validate that an IP address is globally routable.

    Returns its normalized representation.
    """

    try:
        ip = ipaddress.ip_address(address)

        # Reject IPv4-mapped IPv6 addresses if their
        # underlying IPv4 address is not globally routable.
        if isinstance(ip, ipaddress.IPv6Address):
            if ip.ipv4_mapped is not None:
                ip = ip.ipv4_mapped

        if not ip.is_global:
            raise UnsafeWebsiteURLError(
                "Website resolves to a non-public IP address."
            )

        return str(ip)

    except ValueError as exc:
        if isinstance(exc, UnsafeWebsiteURLError):
            raise

        raise UnsafeWebsiteURLError(
            "Invalid IP address."
        ) from exc


def resolve_public_addresses(
    hostname: str,
    port: int
) -> list[str]:
    """
    Resolve a hostname and reject unsafe IP addresses.

    Every resolved address must be globally routable.
    """

    try:
        results = socket.getaddrinfo(
            hostname,
            port,
            type=socket.SOCK_STREAM
        )

    except socket.gaierror as exc:
        raise WebsiteDNSResolutionError(
            "Hostname could not be resolved."
        ) from exc

    if not results:
        raise WebsiteDNSResolutionError(
            "Hostname did not resolve to an IP address."
        )

    addresses = set()

    for result in results:
        address = result[4][0].split("%")[0]

        addresses.add(
            validate_ip_address(address)
        )

    return sorted(addresses)


def validate_website_url(url: str) -> str:
    """
    Validate and normalize a customer-provided website URL.

    This function validates URL syntax and policy only.
    DNS resolution and public-IP validation must happen
    immediately before establishing a connection.
    """

    if not isinstance(url, str) or not url.strip():
        raise UnsafeWebsiteURLError(
            "A valid website URL is required."
        )

    try:
        parsed = urlsplit(url.strip())

        # Only HTTP and HTTPS are supported.
        if parsed.scheme.lower() not in ("http", "https"):
            raise UnsafeWebsiteURLError(
                "Only HTTP and HTTPS URLs are allowed."
            )

        if not parsed.hostname:
            raise UnsafeWebsiteURLError(
                "URL must contain a valid hostname."
            )

        # Reject credentials inside URLs.
        if (
            parsed.username is not None
            or parsed.password is not None
        ):
            raise UnsafeWebsiteURLError(
                "URLs containing credentials are not allowed."
            )

        hostname = parsed.hostname.lower().rstrip(".")

        if not hostname:
            raise UnsafeWebsiteURLError(
                "Invalid hostname."
            )

        if "%" in hostname:
            raise UnsafeWebsiteURLError(
                "Scoped IP addresses are not allowed."
            )

        if (
            hostname == "localhost"
            or hostname.endswith(".localhost")
        ):
            raise UnsafeWebsiteURLError(
                "Localhost URLs are not allowed."
            )

        scheme = parsed.scheme.lower()
        port = parsed.port

        if port is None:
            port = 443 if scheme == "https" else 80

        if port not in (80, 443):
            raise UnsafeWebsiteURLError(
                "Only ports 80 and 443 are allowed."
            )

        # Normalize internationalized domain names.
        try:
            hostname = hostname.encode("idna").decode("ascii")

        except UnicodeError as exc:
            raise UnsafeWebsiteURLError(
                "Invalid hostname."
            ) from exc

        # IP literals can be validated immediately.
        # Hostnames are resolved later by the secure
        # connection path, not during URL normalization.
        try:
            ipaddress.ip_address(hostname)

        except ValueError:
            pass

        else:
            validate_ip_address(hostname)

        normalized_netloc = hostname

        if ":" in hostname:
            normalized_netloc = f"[{hostname}]"

        if parsed.port is not None:
            normalized_netloc = (
                f"{normalized_netloc}:{port}"
            )

        return urlunsplit((
            scheme,
            normalized_netloc,
            parsed.path or "/",
            parsed.query,
            ""
        ))

    except UnsafeWebsiteURLError:
        raise

    except ValueError as exc:
        raise UnsafeWebsiteURLError(
            "Invalid website URL."
        ) from exc
