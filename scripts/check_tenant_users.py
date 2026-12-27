import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from src.database.connection import SessionLocal
from src.database import models

db = SessionLocal()

try:
    customers = db.query(models.Customer).all()

    print("\nCUSTOMER ACCOUNT VERIFICATION")
    print("=" * 40)

    for customer in customers:
        users = db.query(models.User).filter(
            models.User.customer_id == customer.customer_id
        ).all()

        print(f"\nCustomer: {customer.customer_id}")
        print(f"Name: {customer.name}")
        print(f"User accounts: {len(users)}")

        for user in users:
            print(f"  Email: {user.email}")
            print(f"  Role: {user.role}")

finally:
    db.close()