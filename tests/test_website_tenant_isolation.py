
from src.database import models
from src.website import crud
from src.api.main import app
from fastapi.testclient import TestClient

from tests.test_api import get_auth_headers


client = TestClient(app)


def test_website_monitors_are_isolated_between_customers(db_session):
    # Authenticate both customers.
    customer_a_headers = get_auth_headers(
        "dev-customer-001",
        "TELRYNOX_TEST_A_EMAIL",
        "TELRYNOX_TEST_A_PASSWORD"
    )

    customer_b_headers = get_auth_headers(
        "tenant-test-002",
        "TELRYNOX_TEST_B_EMAIL",
        "TELRYNOX_TEST_B_PASSWORD"
    )

    # Customer A creates a website monitor.
    create_response = client.post(
        "/websites",
        headers=customer_a_headers,
        json={
           "name": "Customer A Tenant Isolation Test",
            "url": "https://www.iana.org",
            "check_interval_seconds": 60,
            "timeout_seconds": 10
        }
    )

    assert create_response.status_code == 201, create_response.text

    monitor_id = create_response.json()["monitor_id"]

    try:
        # Customer A can retrieve its own monitor.
        own_response = client.get(
            f"/websites/{monitor_id}",
            headers=customer_a_headers
        )

        assert own_response.status_code == 200
        assert own_response.json()["monitor_id"] == monitor_id

        # Customer B cannot retrieve Customer A's monitor.
        foreign_response = client.get(
            f"/websites/{monitor_id}",
            headers=customer_b_headers
        )

        assert foreign_response.status_code == 404

        # Customer B's website list must not contain Customer A's monitor.
        customer_b_list = client.get(
            "/websites",
            headers=customer_b_headers
        )

        assert customer_b_list.status_code == 200

        customer_b_monitor_ids = {
            monitor["monitor_id"]
            for monitor in customer_b_list.json()
        }

        assert monitor_id not in customer_b_monitor_ids

        # Customer B cannot delete Customer A's monitor.
        foreign_delete = client.delete(
            f"/websites/{monitor_id}",
            headers=customer_b_headers
        )

        assert foreign_delete.status_code == 404

        # Customer A's monitor must still exist.
        verify_response = client.get(
            f"/websites/{monitor_id}",
            headers=customer_a_headers
        )

        assert verify_response.status_code == 200

    finally:
        # Clean up using Customer A's own authorization.
        cleanup_response = client.delete(
            f"/websites/{monitor_id}",
            headers=customer_a_headers
        )

        assert cleanup_response.status_code == 200


def test_duplicate_active_website_returns_409(db_session):

    customer_a_headers = get_auth_headers(
        "dev-customer-001",
        "TELRYNOX_TEST_A_EMAIL",
        "TELRYNOX_TEST_A_PASSWORD"
    )

    unique_url = "https://duplicate-active-test.iana.org"

    payload = {
        "name": "Duplicate URL Test",
        "url": unique_url,
        "check_interval_seconds": 60,
        "timeout_seconds": 10
    }

    first_response = client.post(
        "/websites",
        headers=customer_a_headers,
        json=payload
    )

    assert first_response.status_code == 201

    second_response = client.post(
        "/websites",
        headers=customer_a_headers,
        json=payload
    )

    assert second_response.status_code == 409
    assert "already being monitored" in second_response.json()["detail"]

    # Clean up.
    cleanup_response = client.delete(
        f"/websites/{first_response.json()['monitor_id']}",
        headers=customer_a_headers
    )

    assert cleanup_response.status_code == 200


def test_duplicate_inactive_website_returns_409(db_session):

    customer_a_headers = get_auth_headers(
        "dev-customer-001",
        "TELRYNOX_TEST_A_EMAIL",
        "TELRYNOX_TEST_A_PASSWORD"
    )

    unique_url = "https://duplicate-inactive-test.iana.org"

    payload = {
        "name": "Inactive Duplicate URL Test",
        "url": unique_url,
        "check_interval_seconds": 60,
        "timeout_seconds": 10
    }

    first_response = client.post(
        "/websites",
        headers=customer_a_headers,
        json=payload
    )

    assert first_response.status_code == 201

    monitor_id = first_response.json()["monitor_id"]

    delete_response = client.delete(
        f"/websites/{monitor_id}",
        headers=customer_a_headers
    )

    assert delete_response.status_code == 200

    duplicate_response = client.post(
        "/websites",
        headers=customer_a_headers,
        json=payload
    )

    assert duplicate_response.status_code == 409
    assert "inactive monitor already exists" in (
        duplicate_response.json()["detail"]
    )

    # The original monitor should still exist.
    stored_response = client.get(
        f"/websites/{monitor_id}",
        headers=customer_a_headers
    )

    assert stored_response.status_code == 200
    assert stored_response.json()["is_active"] is False


def test_customer_can_reactivate_own_website_monitor(db_session):

    customer_a_headers = get_auth_headers(
        "dev-customer-001",
        "TELRYNOX_TEST_A_EMAIL",
        "TELRYNOX_TEST_A_PASSWORD"
    )

    payload = {
        "name": "API Reactivation Test",
        "url": "https://reactivation-api-test.iana.org",
        "check_interval_seconds": 60,
        "timeout_seconds": 10
    }

    # Create monitor.
    create_response = client.post(
        "/websites",
        headers=customer_a_headers,
        json=payload
    )

    assert create_response.status_code == 201

    monitor_id = create_response.json()["monitor_id"]

    # Deactivate monitor.
    delete_response = client.delete(
        f"/websites/{monitor_id}",
        headers=customer_a_headers
    )

    assert delete_response.status_code == 200

    # Reactivate monitor.
    reactivate_response = client.post(
        f"/websites/{monitor_id}/reactivate",
        headers=customer_a_headers
    )

    assert reactivate_response.status_code == 200
    assert reactivate_response.json()["is_active"] is True
    assert reactivate_response.json()["monitor_id"] == monitor_id

    # Verify it appears in the active monitor list.
    list_response = client.get(
        "/websites",
        headers=customer_a_headers
    )

    assert list_response.status_code == 200

    returned_ids = {
        monitor["monitor_id"]
        for monitor in list_response.json()
    }

    assert monitor_id in returned_ids

    # Clean up.
    cleanup_response = client.delete(
        f"/websites/{monitor_id}",
        headers=customer_a_headers
    )

    assert cleanup_response.status_code == 200


def test_customer_cannot_reactivate_another_customers_monitor(db_session):

    customer_a_headers = get_auth_headers(
        "dev-customer-001",
        "TELRYNOX_TEST_A_EMAIL",
        "TELRYNOX_TEST_A_PASSWORD"
    )

    customer_b_headers = get_auth_headers(
        "tenant-test-002",
        "TELRYNOX_TEST_B_EMAIL",
        "TELRYNOX_TEST_B_PASSWORD"
    )

    payload = {
        "name": "Cross Tenant Reactivation Test",
        "url": "https://cross-tenant-reactivation.iana.org",
        "check_interval_seconds": 60,
        "timeout_seconds": 10
    }

    # Customer A creates a monitor.
    create_response = client.post(
        "/websites",
        headers=customer_a_headers,
        json=payload
    )

    assert create_response.status_code == 201

    monitor_id = create_response.json()["monitor_id"]

    # Customer A deactivates it.
    delete_response = client.delete(
        f"/websites/{monitor_id}",
        headers=customer_a_headers
    )

    assert delete_response.status_code == 200

    # Customer B attempts to reactivate Customer A's monitor.
    foreign_response = client.post(
        f"/websites/{monitor_id}/reactivate",
        headers=customer_b_headers
    )

    assert foreign_response.status_code == 404

    # Verify Customer A's monitor remains inactive.
    verify_response = client.get(
        f"/websites/{monitor_id}",
        headers=customer_a_headers
    )

    assert verify_response.status_code == 200
    assert verify_response.json()["is_active"] is False

    # Customer A cleans up.
    cleanup_response = client.delete(
        f"/websites/{monitor_id}",
        headers=customer_a_headers
    )

    assert cleanup_response.status_code == 200
