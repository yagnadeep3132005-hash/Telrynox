import asyncio

from src.website.service import check_website


async def main():

    print("\nTesting integrated website monitoring...")

    result = await check_website(
        url="https://example.com",
        timeout_seconds=10
    )

    print("\nIntegrated Monitoring Result")
    print("----------------------------")

    for key, value in result.items():
        print(f"{key}: {value}")

    assert result["is_available"] is True
    assert result["http_status_code"] == 200
    assert result["ssl_valid"] is True
    assert result["ssl_expiry_date"] is not None
    assert result["error_type"] is None

    print("\nPASS — HTTP availability verified")
    print("PASS — HTTP status verified")
    print("PASS — SSL certificate verified")
    print("PASS — Certificate expiry retrieved")
    print("PASS — No monitoring errors")


if __name__ == "__main__":
    asyncio.run(main())