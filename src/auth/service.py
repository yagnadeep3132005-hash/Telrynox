
import uuid

from sqlalchemy.orm import Session

from src.database import models
from src.auth.security import hash_password, verify_password


def create_user(
    db: Session,
    customer_id: str,
    email: str,
    password: str,
    role: str = "member"
):
    """Create a user belonging to a specific customer."""

    email = email.strip().lower()

    if role not in ("admin", "member"):
        raise ValueError("Invalid user role")

    existing_user = db.query(models.User).filter(
        models.User.customer_id == customer_id,
        models.User.email == email
    ).first()

    if existing_user:
        raise ValueError("User already exists for this customer")

    user = models.User(
        user_id=str(uuid.uuid4()),
        customer_id=customer_id,
        email=email,
        hashed_password=hash_password(password),
        role=role,
        is_active=True
    )

    try:
        db.add(user)
        db.commit()
        db.refresh(user)
        return user

    except Exception:
        db.rollback()
        raise


def authenticate_user(
    db: Session,
    customer_id: str,
    email: str,
    password: str
):
    """Authenticate a user within a specific customer."""

    email = email.strip().lower()

    user = db.query(models.User).filter(
        models.User.customer_id == customer_id,
        models.User.email == email
    ).first()

    if user is None:
        return None

    if not user.is_active:
        return None

    if not verify_password(password, user.hashed_password):
        return None

    return user
