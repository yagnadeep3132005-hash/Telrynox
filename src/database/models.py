
from sqlalchemy import (
    Column,
    Integer,
    Boolean,
    Float,
    Text,
    DateTime,
    String,
    JSON,
    ForeignKey,
    ForeignKeyConstraint,
    UniqueConstraint,
    CheckConstraint
)

from sqlalchemy.sql import func

from src.database.connection import Base

from uuid import uuid4
# ==========================================
# CUSTOMER MODEL
# ==========================================

class Customer(Base):

    __tablename__ = "customers"

    customer_id = Column(
        String(64),
        primary_key=True
    )

    name = Column(
        String(255),
        nullable=False
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )


# ==========================================
# ANOMALY ALERT MODEL
# ==========================================

class AnomalyAlert(Base):

    __tablename__ = "anomaly_alerts"

    id = Column(
        Integer,
        primary_key=True
    )

    customer_id = Column(
        String(64),
        ForeignKey("customers.customer_id"),
        nullable=False,
        index=True
    )

    prediction = Column(
        Integer,
        nullable=False
    )

    anomaly = Column(
        Boolean,
        nullable=False
    )

    anomaly_score = Column(
        Float,
        nullable=False
    )

    threshold = Column(
        Float,
        nullable=False
    )

    message = Column(
        Text,
        nullable=False
    )

    created_at = Column(
        DateTime,
        server_default=func.now()
    )


# ==========================================
# TELEMETRY METRIC MODEL
# ==========================================

class TelemetryMetric(Base):

    __tablename__ = "telemetry_metrics"

    __table_args__ = (
        ForeignKeyConstraint(
            ["collector_id", "customer_id"],
            [
                "collectors.collector_id",
                "collectors.customer_id"
            ],
            name="fk_telemetry_metrics_collector_customer"
        ),
    )

    id = Column(
        Integer,
        primary_key=True,
        index=True
    )

    customer_id = Column(
        String(64),
        ForeignKey("customers.customer_id"),
        nullable=False,
        index=True
    )

    collector_id = Column(
        String(100),
        ForeignKey("collectors.collector_id"),
        nullable=True,
        index=True
    )

    timestamp = Column(
        DateTime(timezone=True),
        nullable=False,
        index=True
    )

    source_type = Column(
        String(50),
        nullable=False,
        index=True
    )

    entity_id = Column(
        String(255),
        nullable=False,
        index=True
    )

    metric_name = Column(
        String(100),
        nullable=False,
        index=True
    )

    metric_value = Column(
        Float,
        nullable=False
    )

    unit = Column(
        String(50),
        nullable=False
    )

    hostname = Column(
        String(255),
        nullable=True
    )

    tags = Column(
        JSON,
        nullable=False,
        default=dict
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )


# ==========================================
# COLLECTOR MODEL
# ==========================================

class Collector(Base):

    __tablename__ = "collectors"

    __table_args__ = (
        UniqueConstraint(
            "collector_id",
            "customer_id",
            name="uq_collectors_collector_customer"
        ),
    )

    collector_id = Column(
        String(100),
        primary_key=True
    )

    customer_id = Column(
        String(64),
        ForeignKey("customers.customer_id"),
        nullable=False,
        index=True
    )

    name = Column(
        String(255),
        nullable=False
    )

    api_key_hash = Column(
        String(64),
        nullable=False,
        unique=True
    )

    is_active = Column(
        Boolean,
        nullable=False,
        default=True
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )

    last_seen_at = Column(
        DateTime(timezone=True),
        nullable=True
    )


# ==========================================
# USER MODEL
# ==========================================

class User(Base):

    __tablename__ = "users"

    __table_args__ = (
        UniqueConstraint(
            "customer_id",
            "email",
            name="uq_users_customer_email"
        ),
    )

    user_id = Column(
        String(64),
        primary_key=True
    )

    customer_id = Column(
        String(64),
        ForeignKey("customers.customer_id"),
        nullable=False,
        index=True
    )

    email = Column(
        String(255),
        nullable=False
    )

    hashed_password = Column(
        String(255),
        nullable=False
    )

    role = Column(
        String(30),
        nullable=False,
        default="member"
    )

    is_active = Column(
        Boolean,
        nullable=False,
        default=True
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )


# ==========================================
# TELEMETRY BATCH MODEL
# ==========================================

class TelemetryBatch(Base):

    __tablename__ = "telemetry_batches"

    __table_args__ = (
        UniqueConstraint(
            "collector_id",
            "batch_id",
            name="uq_telemetry_batches_collector_batch"
        ),
    )

    id = Column(
        Integer,
        primary_key=True
    )

    collector_id = Column(
        String(100),
        ForeignKey("collectors.collector_id"),
        nullable=False,
        index=True
    )

    batch_id = Column(
        String(36),
        nullable=False
    )

    payload_hash = Column(
        String(64),
        nullable=False
    )

    total_records = Column(
        Integer,
        nullable=False
    )

    telemetry_ids = Column(
        JSON,
        nullable=False
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )

# ==========================================
# WEBSITE MONITOR MODEL
# ==========================================

class WebsiteMonitor(Base):

    __tablename__ = "website_monitors"

    __table_args__ = (
        UniqueConstraint(
            "monitor_id",
            "customer_id",
            name="uq_website_monitors_monitor_customer"
        ),
        UniqueConstraint(
            "customer_id",
            "url",
            name="uq_website_monitors_customer_url"
        ),
        CheckConstraint(
            "check_interval_seconds > 0",
            name="ck_website_monitors_positive_interval"
        ),
        CheckConstraint(
            "timeout_seconds > 0",
            name="ck_website_monitors_positive_timeout"
        ),
    )

    monitor_id = Column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid4())
    )

    customer_id = Column(
        String(64),
        ForeignKey("customers.customer_id"),
        nullable=False,
        index=True
    )

    name = Column(
        String(255),
        nullable=False
    )

    url = Column(
        String(2048),
        nullable=False
    )

    check_interval_seconds = Column(
        Integer,
        nullable=False,
        default=60
    )

    timeout_seconds = Column(
        Integer,
        nullable=False,
        default=10
    )

    is_active = Column(
        Boolean,
        nullable=False,
        default=True
    )

    next_check_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        index=True
    )

    lease_expires_at = Column(
        DateTime(timezone=True),
        nullable=True
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )

# ==========================================
# WEBSITE CHECK RESULT MODEL
# ==========================================

class WebsiteCheckResult(Base):

    __tablename__ = "website_check_results"

    __table_args__ = (
        ForeignKeyConstraint(
            ["monitor_id", "customer_id"],
            [
                "website_monitors.monitor_id",
                "website_monitors.customer_id"
            ],
            name="fk_website_results_monitor_customer"
        ),
        CheckConstraint(
            "response_time_ms IS NULL OR response_time_ms >= 0",
            name="ck_website_results_nonnegative_response_time"
        ),
    )

    id = Column(
        Integer,
        primary_key=True
    )

    monitor_id = Column(
        String(36),
        nullable=False,
        index=True
    )

    customer_id = Column(
        String(64),
        nullable=False,
        index=True
    )

    checked_at = Column(
        DateTime(timezone=True),
        nullable=False,
        index=True
    )

    is_available = Column(
        Boolean,
        nullable=False
    )

    http_status_code = Column(
        Integer,
        nullable=True
    )

    response_time_ms = Column(
        Float,
        nullable=True
    )

    ssl_valid = Column(
        Boolean,
        nullable=True
    )

    ssl_expiry_date = Column(
        DateTime(timezone=True),
        nullable=True
    )
    ssl_status = Column(
        String(20),
        nullable=True,
        index=True
    )

    error_message = Column(
        Text,
        nullable=True
    )

    error_type = Column(
        String(50),
        nullable=True,
        index=True
    )