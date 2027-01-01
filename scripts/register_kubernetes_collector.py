
import sys
import hashlib
import secrets

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.database.connection import SessionLocal
from src.database.models import Collector, Customer


COLLECTOR_ID = "kubernetes-monitor-collector-001"
CUSTOMER_ID = "dev-customer-001"
COLLECTOR_NAME = "Kubernetes Infrastructure Collector"

ENV_PATH = PROJECT_ROOT / ".env"
ENV_KEY = "TELRYNOX_KUBERNETES_COLLECTOR_API_KEY"


def main():

    # Check environment configuration before database changes.
    env_content = (
        ENV_PATH.read_text(encoding="utf-8")
        if ENV_PATH.exists()
        else ""
    )

    if any(
        line.strip().startswith(f"{ENV_KEY}=")
        for line in env_content.splitlines()
    ):
        raise RuntimeError(
            "Kubernetes API-key variable already exists in .env. "
            "Registration stopped without changes."
        )

    db = SessionLocal()

    try:

        # Verify that the intended customer exists.
        customer = db.query(Customer).filter(
            Customer.customer_id == CUSTOMER_ID
        ).first()

        if customer is None:
            raise RuntimeError(
                "Target customer does not exist. "
                "Registration stopped."
            )

        # Prevent duplicate collector registration.
        existing = db.query(Collector).filter(
            Collector.collector_id == COLLECTOR_ID
        ).first()

        if existing:
            raise RuntimeError(
                "Kubernetes collector is already registered. "
                "No changes were made."
            )

        # Generate a secure, unique API key.
        api_key = secrets.token_urlsafe(32)

        # Store only the SHA-256 hash in PostgreSQL.
        api_key_hash = hashlib.sha256(
            api_key.encode("utf-8")
        ).hexdigest()

        collector = Collector(
            collector_id=COLLECTOR_ID,
            customer_id=CUSTOMER_ID,
            name=COLLECTOR_NAME,
            api_key_hash=api_key_hash,
            is_active=True
        )

        db.add(collector)
        db.commit()

        # Save the original key locally.
        try:
            with ENV_PATH.open("a", encoding="utf-8") as file:
                file.write(f"\n{ENV_KEY}={api_key}\n")

        except Exception:
            db.delete(collector)
            db.commit()
            raise

        print("\nKubernetes collector registered successfully.")
        print("Collector ID:", COLLECTOR_ID)
        print("Customer ID:", CUSTOMER_ID)
        print("API key saved in .env.")
        print("Only its SHA-256 hash is stored in PostgreSQL.")
        print("The API key was not printed.")

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


if __name__ == "__main__":
    main()
