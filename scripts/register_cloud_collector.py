
import sys
import hashlib
import secrets

from pathlib import Path

# --------------------------------------------------
# 1. Add project root to Python import path
# --------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

# --------------------------------------------------
# 2. Import database components
# --------------------------------------------------

from src.database.connection import SessionLocal
from src.database.models import Collector, Customer

# --------------------------------------------------
# 3. Cloud collector configuration
# --------------------------------------------------

COLLECTOR_ID = "cloud-monitor-collector-001"
CUSTOMER_ID = "dev-customer-001"
COLLECTOR_NAME = "Cloud Infrastructure Collector"

ENV_PATH = PROJECT_ROOT / ".env"
ENV_KEY = "TELRYNOX_CLOUD_COLLECTOR_API_KEY"


# --------------------------------------------------
# 4. Register cloud collector
# --------------------------------------------------

def main():

    # Check environment before making database changes.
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
            "Cloud collector API-key variable already exists "
            "in .env. Registration stopped without changes."
        )

    db = SessionLocal()

    try:

        # Verify target customer exists.
        customer = db.query(Customer).filter(
            Customer.customer_id == CUSTOMER_ID
        ).first()

        if customer is None:
            raise RuntimeError(
                "Target customer does not exist. "
                "Cloud collector registration stopped."
            )

        # Prevent duplicate registration.
        existing = db.query(Collector).filter(
            Collector.collector_id == COLLECTOR_ID
        ).first()

        if existing:
            raise RuntimeError(
                "Cloud collector is already registered. "
                "No changes were made."
            )

        # Generate a secure random API key.
        api_key = secrets.token_urlsafe(32)

        # Store only its SHA-256 hash in PostgreSQL.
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

        # Save original API key locally.
        try:
            with ENV_PATH.open("a", encoding="utf-8") as file:
                file.write(f"\n{ENV_KEY}={api_key}\n")

        except Exception:
            # Remove registration if saving the key fails.
            db.delete(collector)
            db.commit()
            raise

        print("\nCloud collector registered successfully!")
        print("Collector ID:", COLLECTOR_ID)
        print("Customer ID:", CUSTOMER_ID)
        print("Collector name:", COLLECTOR_NAME)
        print("API key saved in .env.")
        print("Only its SHA-256 hash is stored in PostgreSQL.")
        print("The API key was not printed.")

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


# --------------------------------------------------
# 5. Execute
# --------------------------------------------------

if __name__ == "__main__":
    main()
