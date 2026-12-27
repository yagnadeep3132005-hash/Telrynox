
import sys
import hashlib
import secrets
from pathlib import Path

# --------------------------------------------------
# 1. Add the project root to Python's import path
# --------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

# --------------------------------------------------
# 2. Import database components
# --------------------------------------------------

from src.database.connection import SessionLocal
from src.database.models import Collector

# --------------------------------------------------
# 3. Collector configuration
# --------------------------------------------------

COLLECTOR_ID = "windows-server-collector-001"
CUSTOMER_ID = "dev-customer-001"
COLLECTOR_NAME = "Windows Server Collector"

ENV_PATH = PROJECT_ROOT / ".env"
ENV_KEY = "TELRYNOX_COLLECTOR_API_KEY"


# --------------------------------------------------
# 4. Register collector
# --------------------------------------------------

def main():

    db = SessionLocal()

    try:
        # Check whether this collector already exists.
        existing = db.query(Collector).filter(
            Collector.collector_id == COLLECTOR_ID
        ).first()

        if existing:
            print("This collector is already registered.")
            print("No changes were made.")
            return

        # Generate a secure random API key.
        api_key = secrets.token_urlsafe(32)

        # Hash the API key before storing it in the database.
        api_key_hash = hashlib.sha256(
            api_key.encode("utf-8")
        ).hexdigest()

        # Create collector database record.
        collector = Collector(
            collector_id=COLLECTOR_ID,
            customer_id=CUSTOMER_ID,
            name=COLLECTOR_NAME,
            api_key_hash=api_key_hash,
            is_active=True
        )

        db.add(collector)
        db.commit()

        # Check whether the key already exists in .env.
        env_content = (
            ENV_PATH.read_text(encoding="utf-8")
            if ENV_PATH.exists()
            else ""
        )

        if any(
            line.strip().startswith(f"{ENV_KEY}=")
            for line in env_content.splitlines()
        ):
            print(
                "WARNING: Collector registered, but an existing "
                "API-key variable was found in .env."
            )
            print(
                "Do not overwrite it automatically. "
                "The newly generated key was not saved."
            )
            print(
                "Contact me before proceeding with authentication."
            )
            return

        # Save the original API key locally.
        with ENV_PATH.open("a", encoding="utf-8") as file:
            file.write(f"\n{ENV_KEY}={api_key}\n")

        print("\nCollector registered successfully!")
        print(f"Collector ID: {COLLECTOR_ID}")
        print(f"Customer ID: {CUSTOMER_ID}")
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
