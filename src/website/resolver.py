
import asyncio
import ipaddress
import socket

from aiohttp.abc import AbstractResolver

from src.website.security import (
    UnsafeWebsiteURLError,
    validate_ip_address
)


class PublicDNSResolver(AbstractResolver):
    """
    Resolve website hostnames asynchronously.

    Reject unsafe IP addresses and return only validated
    destination IPs to aiohttp.

    This pins the connection to the IP addresses validated
    during DNS resolution.
    """

    async def resolve(
        self,
        host: str,
        port: int = 0,
        family: int = socket.AF_INET
    ) -> list[dict]:

        loop = asyncio.get_running_loop()

        try:
            results = await loop.getaddrinfo(
                host,
                port,
                family=family,
                type=socket.SOCK_STREAM
            )

        except socket.gaierror as exc:
            # Preserve the DNS exception type so that
            # service.py can correctly classify DNS_ERROR.
            raise socket.gaierror(
                socket.EAI_NONAME,
                "Website hostname could not be resolved."
            ) from exc

        if not results:
            raise socket.gaierror(
                socket.EAI_NONAME,
                "Hostname did not resolve to an IP address."
            )

        resolved = {}

        for result in results:

            address = result[4][0].split("%")[0]

            try:
                normalized_ip = validate_ip_address(address)

            except UnsafeWebsiteURLError as exc:
                raise OSError(
                    "Connection to a non-public IP address blocked."
                ) from exc

            ip = ipaddress.ip_address(normalized_ip)

            resolved[normalized_ip] = {
                "hostname": host,
                "host": normalized_ip,
                "port": port,
                "family": (
                    socket.AF_INET
                    if isinstance(ip, ipaddress.IPv4Address)
                    else socket.AF_INET6
                ),
                "proto": socket.IPPROTO_TCP,
                "flags": 0
            }

        return list(resolved.values())

    async def close(self) -> None:
        """Release resolver resources."""
        return None
