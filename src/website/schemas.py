
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator

from datetime import datetime
class WebsiteMonitorCreate(BaseModel):
    """Request schema for registering a website."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=255)

    url: HttpUrl

    check_interval_seconds: int = Field(
        default=60,
        ge=30,
        le=86400
    )

    timeout_seconds: int = Field(
        default=10,
        ge=1,
        le=60
    )

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        value = value.strip()

        if not value:
            raise ValueError("Website name cannot be empty")

        return value


class WebsiteMonitorResponse(BaseModel):
    """Response schema for a registered website."""

    model_config = ConfigDict(from_attributes=True)

    monitor_id: str
    name: str
    url: str
    check_interval_seconds: int
    timeout_seconds: int
    is_active: bool
    created_at: datetime
