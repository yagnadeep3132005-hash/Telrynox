import pytest

from src.website.security import (
    UnsafeWebsiteURLError,
    validate_website_url
)


# --------------------------------------------------
# Valid website URLs
# --------------------------------------------------

@pytest.mark.parametrize(
    "url, expected",
    [
        (
            "https://example.com",
            "https://example.com/"
        ),
        (
            "http://example.com/health",
            "http://example.com/health"
        ),
        (
            "https://example.com:443/status",
            "https://example.com:443/status"
        ),
        (
            "https://8.8.8.8",
            "https://8.8.8.8/"
        ),
    ]
)
def test_valid_website_urls(url, expected):
    result = validate_website_url(url)

    assert result == expected


# --------------------------------------------------
# Invalid URL schemes and syntax
# --------------------------------------------------

@pytest.mark.parametrize(
    "url",
    [
        "",
        "   ",
        "ftp://example.com",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "example.com",
        "http://",
        "http://example.com:8080",
        "https://example.com:9999",
        "https://user:password@example.com",
        "https://[invalid-ip"
    ]
)
def test_invalid_website_urls_rejected(url):
    with pytest.raises(UnsafeWebsiteURLError):
        validate_website_url(url)


# --------------------------------------------------
# Localhost and private IP protection
# --------------------------------------------------

@pytest.mark.parametrize(
    "url",
    [
        "http://localhost",
        "http://localhost:80",
        "http://server.localhost",
        "http://127.0.0.1",
        "http://10.0.0.1",
        "http://172.16.0.1",
        "http://192.168.1.1",
        "http://169.254.169.254",
        "http://[::1]",
        "http://[fc00::1]",
        "http://[fe80::1]",
        "http://[::ffff:127.0.0.1]"
    ]
)
def test_private_and_local_urls_rejected(url):
    with pytest.raises(UnsafeWebsiteURLError):
        validate_website_url(url)


# --------------------------------------------------
# URL normalization
# --------------------------------------------------

def test_url_scheme_is_normalized():
    result = validate_website_url(
        "HTTPS://EXAMPLE.COM/health"
    )

    assert result == "https://example.com/health"


def test_url_fragment_is_removed():
    result = validate_website_url(
        "https://example.com/status#section"
    )

    assert result == "https://example.com/status"