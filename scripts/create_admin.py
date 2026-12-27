
import getpass
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy.orm import Session

from src.database.connection import SessionLocal
from src.database import models
from src.auth.service import create_user


CUSTOMER_ID = "dev-customer-001"


def main():
    db: Session = SessionLocal()

    try:
        # Verify that the development customer exists.
        customer = db.query(models.Customer).filter(
            models.Customer.customer_id == CUSTOMER_ID
        ).first()

        if customer is None:
            print("Development customer does not exist.")
            return

        print("Telrynox Development Administrator Setup")
        print("----------------------------------------")

        email_input = input("Enter administrator email: ").strip()

        try:
            email = str(
                TypeAdapter(EmailStr).validate_python(email_input)
            ).lower()
        except ValidationError:
            print("Invalid email address.")
            return

        # Prevent accidental duplicate accounts.
        existing_user = db.query(models.User).filter(
            models.User.customer_id == CUSTOMER_ID,
            models.User.email == email
        ).first()

        if existing_user:
            print("An account with this email already exists.")
            print("No changes were made.")
            return

        password = getpass.getpass("Enter administrator password: ")
        confirm_password = getpass.getpass("Confirm administrator password: ")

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
            role="admin"
        )

        print("\nAdministrator created successfully.")
        print("User ID:", user.user_id)
        print("Customer ID:", user.customer_id)
        print("Email:", user.email)
        print("Role:", user.role)
        print("Password was not displayed or stored in plaintext.")

    finally:
        db.close()


if __name__ == "__main__":
    main()
