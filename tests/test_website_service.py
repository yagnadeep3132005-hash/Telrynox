
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import pytest

from src.website.service import check_website
from src.website.security import WebsiteDNSResolutionError

from contextlib import asynccontextmanager


def mock_response_context(response):
    @asynccontextmanager
    async def context(*args, **kwargs):
        yield response

    return context


# --------------------------------------------------
# 1. Successful HTTP monitoring
# --------------------------------------------------

@pytest.mark.anyio
async def test_successful_website_check():

    response = MagicMock()
    response.status = 200

    mock_request = mock_response_context(response)


    class MockSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

    with patch(
        "src.website.service.create_secure_session",
        return_value=MockSession()
    ), patch(
        "src.website.service.secure_website_request",
        side_effect=mock_request
    ), patch(
        "src.website.service.check_ssl_certificate",
        new_callable=AsyncMock,
        return_value={
            "ssl_valid": True,
            "ssl_expiry_date": None,
            "ssl_error": None
        }
    ):

        result = await check_website("https://example.com")

    assert result["is_available"] is True
    assert result["http_status_code"] == 200
    assert result["error_type"] is None
    assert result["ssl_valid"] is True


# --------------------------------------------------
# 2. HTTP 404 classification
# --------------------------------------------------

@pytest.mark.anyio
async def test_http_404_is_classified_correctly():

    response = MagicMock()
    response.status = 404

    mock_request = mock_response_context(response)


    class MockSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

    with patch(
        "src.website.service.create_secure_session",
        return_value=MockSession()
    ), patch(
        "src.website.service.secure_website_request",
        side_effect=mock_request
    ), patch(
        "src.website.service.check_ssl_certificate",
        new_callable=AsyncMock,
        return_value={
            "ssl_valid": True,
            "ssl_expiry_date": None,
            "ssl_error": None
        }
    ):

        result = await check_website("https://example.com/missing")

    assert result["is_available"] is False
    assert result["http_status_code"] == 404
    assert result["error_type"] == "HTTP_ERROR"
    assert result["ssl_valid"] is True


# --------------------------------------------------
# 3. DNS failure classification
# --------------------------------------------------

@pytest.mark.anyio
async def test_dns_failure_classification():

    class MockSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

    with patch(
        "src.website.service.create_secure_session",
        return_value=MockSession()
    ), patch(
        "src.website.service.secure_website_request",
        side_effect=WebsiteDNSResolutionError(
            "Hostname could not be resolved."
        )
    ), patch(
        "src.website.service.check_ssl_certificate",
        new_callable=AsyncMock,
        return_value={
            "ssl_valid": True,
            "ssl_expiry_date": None,
            "ssl_error": None
        }
    ):

        result = await check_website(
            "https://nonexistent.example.com"
        )

    assert result["is_available"] is False
    assert result["error_type"] == "DNS_ERROR"
    assert result["http_status_code"] is None


# --------------------------------------------------
# 4. Timeout classification
# --------------------------------------------------

@pytest.mark.anyio
async def test_timeout_classification():

    class MockSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

    with patch(
        "src.website.service.create_secure_session",
        return_value=MockSession()
    ), patch(
        "src.website.service.secure_website_request",
        side_effect=asyncio.TimeoutError()
    ), patch(
        "src.website.service.check_ssl_certificate",
        new_callable=AsyncMock,
        return_value={
            "ssl_valid": True,
            "ssl_expiry_date": None,
            "ssl_error": None
        }
    ):

        result = await check_website("https://example.com")

    assert result["is_available"] is False
    assert result["error_type"] == "TIMEOUT"


# --------------------------------------------------
# 5. HTTP failure must not hide SSL failure
# --------------------------------------------------

@pytest.mark.anyio
async def test_http_failure_preserves_independent_ssl_result():

    response = MagicMock()
    response.status = 503

    mock_request = mock_response_context(response)


    class MockSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

    with patch(
        "src.website.service.create_secure_session",
        return_value=MockSession()
    ), patch(
        "src.website.service.secure_website_request",
        side_effect=mock_request
    ), patch(
        "src.website.service.check_ssl_certificate",
        new_callable=AsyncMock,
        return_value={
            "ssl_valid": False,
            "ssl_expiry_date": None,
            "ssl_error": "Certificate validation failed."
        }
    ):

        result = await check_website("https://example.com")

    assert result["is_available"] is False
    assert result["error_type"] == "HTTP_ERROR"
    assert result["ssl_valid"] is False
    assert result["ssl_error"] == "Certificate validation failed."


# --------------------------------------------------
# 6. Invalid timeout must be rejected
# --------------------------------------------------

@pytest.mark.anyio
@pytest.mark.parametrize("timeout", [0, -1, 61])
async def test_invalid_timeout_rejected(timeout):

    with pytest.raises(ValueError):
        await check_website(
            "https://example.com",
            timeout_seconds=timeout
        )
