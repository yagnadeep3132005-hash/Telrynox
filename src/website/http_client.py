
import asyncio
import socket
from contextlib import asynccontextmanager

import aiohttp

from src.website.resolver import PublicDNSResolver
from src.website.security import validate_website_url


def create_secure_session() -> aiohttp.ClientSession:
    """
    Create an HTTP session with secure DNS resolution.

    PublicDNSResolver validates every resolved IP address
    before aiohttp establishes a connection.
    """

    resolver = PublicDNSResolver()

    connector = aiohttp.TCPConnector(
        resolver=resolver,
        use_dns_cache=False,
        family=socket.AF_UNSPEC,
        ssl=True,
        limit=50,
        limit_per_host=2,
        force_close=True
    )

    timeout = aiohttp.ClientTimeout(
        total=30,
        connect=20,
        sock_connect=15,
        sock_read=10
    )

    return aiohttp.ClientSession(
        connector=connector,
        timeout=timeout,
        trust_env=False,
        cookie_jar=aiohttp.DummyCookieJar(),
        headers={
            "User-Agent": "Telrynox-Website-Monitor/1.0"
        }
    )


@asynccontextmanager
async def secure_website_request(
    session: aiohttp.ClientSession,
    url: str,
    timeout=None
):
    """
    Validate URL policy and perform a secure HTTP request.

    DNS resolution and public-IP validation are handled
    by PublicDNSResolver immediately before connection.
    """

    validated_url = await asyncio.to_thread(
        validate_website_url,
        url
    )

    async with session.get(
        validated_url,
        allow_redirects=False,
        timeout=timeout
    ) as response:

        yield response