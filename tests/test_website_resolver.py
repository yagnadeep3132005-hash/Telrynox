import socket
from unittest.mock import patch

import pytest

from src.website.resolver import PublicDNSResolver
@pytest.fixture
def anyio_backend():
    return "asyncio"

@pytest.mark.anyio
async def test_public_ip_resolution_allowed():

    resolver = PublicDNSResolver()

    fake_results = [
        (
            socket.AF_INET,
            socket.SOCK_STREAM,
            socket.IPPROTO_TCP,
            "",
            ("8.8.8.8", 443)
        )
    ]

    with patch(
        "asyncio.BaseEventLoop.getaddrinfo",
        return_value=fake_results
    ):
        result = await resolver.resolve(
            "example.com",
            443,
            socket.AF_UNSPEC
        )

    assert len(result) == 1
    assert result[0]["host"] == "8.8.8.8"
    assert result[0]["hostname"] == "example.com"


@pytest.mark.anyio
async def test_private_ip_resolution_blocked():

    resolver = PublicDNSResolver()

    fake_results = [
        (
            socket.AF_INET,
            socket.SOCK_STREAM,
            socket.IPPROTO_TCP,
            "",
            ("192.168.1.10", 443)
        )
    ]

    with patch(
        "asyncio.BaseEventLoop.getaddrinfo",
        return_value=fake_results
    ):
        with pytest.raises(OSError):
            await resolver.resolve(
                "example.com",
                443,
                socket.AF_UNSPEC
            )


@pytest.mark.anyio
async def test_mixed_public_and_private_dns_blocked():

    resolver = PublicDNSResolver()

    fake_results = [
        (
            socket.AF_INET,
            socket.SOCK_STREAM,
            socket.IPPROTO_TCP,
            "",
            ("8.8.8.8", 443)
        ),
        (
            socket.AF_INET,
            socket.SOCK_STREAM,
            socket.IPPROTO_TCP,
            "",
            ("10.0.0.5", 443)
        )
    ]

    with patch(
        "asyncio.BaseEventLoop.getaddrinfo",
        return_value=fake_results
    ):
        with pytest.raises(OSError):
            await resolver.resolve(
                "example.com",
                443,
                socket.AF_UNSPEC
            )


@pytest.mark.anyio
async def test_dns_resolution_failure():

    resolver = PublicDNSResolver()

    with patch(
        "asyncio.BaseEventLoop.getaddrinfo",
        side_effect=socket.gaierror(
            socket.EAI_NONAME,
            "DNS lookup failed"
        )
    ):
        with pytest.raises(socket.gaierror):
            await resolver.resolve(
                "missing.example",
                443,
                socket.AF_UNSPEC
            )


@pytest.mark.anyio
async def test_empty_dns_response_rejected():

    resolver = PublicDNSResolver()

    with patch(
        "asyncio.BaseEventLoop.getaddrinfo",
        return_value=[]
    ):
        with pytest.raises(socket.gaierror):
            await resolver.resolve(
                "example.com",
                443,
                socket.AF_UNSPEC
            )