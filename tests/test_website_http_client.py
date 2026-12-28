from unittest.mock import Mock

import pytest

from src.website.http_client import secure_website_request
from src.website.security import UnsafeWebsiteURLError


@pytest.fixture
def anyio_backend():
    return "asyncio"


class FakeResponse:

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_value, traceback):
        return False


class FakeSession:

    def __init__(self):
        self.get = Mock(return_value=FakeResponse())


@pytest.mark.anyio
async def test_redirects_are_disabled():

    session = FakeSession()

    async with secure_website_request(
        session,
        "https://example.com"
    ):
        pass

    session.get.assert_called_once()

    kwargs = session.get.call_args.kwargs

    assert kwargs["allow_redirects"] is False


@pytest.mark.anyio
async def test_unsafe_url_rejected_before_http_request():

    session = FakeSession()

    with pytest.raises(UnsafeWebsiteURLError):
        async with secure_website_request(
            session,
            "http://127.0.0.1"
        ):
            pass

    session.get.assert_not_called()