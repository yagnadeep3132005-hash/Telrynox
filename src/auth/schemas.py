
from pydantic import BaseModel, EmailStr, Field


class LoginRequest(BaseModel):
    customer_id: str = Field(min_length=1, max_length=64)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
