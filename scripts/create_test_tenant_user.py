import sys
from pathlib import Path
import getpass

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy.orm import Session

from src.database.connection import SessionLocal
from src.database import models
from src.auth.service import create_user


CUSTOMER_ID = "tenant-test-002"


def main():
    db: Session = SessionLocal()

    try:
        customer = db.query(models.Customer).filter(
            models.Customer.customer_id == CUSTOMER_ID
        ).first()

        if customer is None:
            print("Test customer does not exist.")
            return

        print("Telrynox Tenant Isolation Test User")
        print("----------------------------------")

        email_input = input("Enter test user email: ").strip()

        try:
            email = str(
                TypeAdapter(EmailStr).validate_python(email_input)
            ).lower()
        except ValidationError:
            print("Invalid email address.")
            return

        existing_user = db.query(models.User).filter(
            models.User.customer_id == CUSTOMER_ID,
            models.User.email == email
        ).first()

        if existing_user:
            print("This test user already exists.")
            return

        password = getpass.getpass("Enter test password: ")
        confirm_password = getpass.getpass("Confirm test password: ")

        if password != confirm_password:
            print("Passwords do not match.")
            return

        if len(password) < 12:
            print("Password must contain at least 12 characters.")
            return

        user = create_user(
            db=db,
            customer_id=CUSTOMER_ID,
            email=email,
            password=password,
            role="member"
        )

        print("\nTest user created successfully.")
        print("User ID:", user.user_id)
        print("Customer ID:", user.customer_id)
        print("Role:", user.role)

    finally:
        db.close()


if __name__ == "__main__":
    main()