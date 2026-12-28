
from datetime import datetime, timezone
import hashlib
from src.auth.schemas import LoginRequest, TokenResponse
from src.auth.dependencies import get_current_user
from src.auth.service import authenticate_user

from src.auth.security import (
    create_access_token,
    ACCESS_TOKEN_EXPIRE_MINUTES
)
from fastapi import (
    FastAPI,
    Depends,
    Query,
    HTTPException,
    Header
)
import json
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.telemetry.schemas import (
    TelemetryRecord,
    TelemetryBatchRequest
)

from src.api.schemas import (
    PredictionRequest,
    PredictionResponse,
    BatchPredictionRequest,
    BatchPredictionResponse
)

from src.api.model_service import anomaly_service

from src.database.connection import get_db

from src.database import models

from src.database.crud import (
    create_anomaly_alert,
    get_anomaly_alerts,
    get_alert_statistics,
    create_telemetry_metrics,
    get_telemetry_metrics
)

from src.website.schemas import (
    WebsiteMonitorCreate,
    WebsiteMonitorResponse
)

from src.website.crud import (
    create_website_monitor,
    get_customer_website_monitors,
    get_customer_website_monitor,
    delete_website_monitor,
    reactivate_website_monitor
)

# ==========================================
# CREATE FASTAPI APPLICATION
# ==========================================

app = FastAPI(
    title="Telrynox API",
    description="AI-powered infrastructure anomaly detection platform",
    version="1.0.0"
)

def authenticate_collector(
    authorization: str = Header(...),
    db: Session = Depends(get_db)
):
    # Require a Bearer token.
    scheme, separator, api_key = authorization.partition(" ")

    if (
        not separator
        or scheme.lower() != "bearer"
        or not api_key.strip()
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid collector authentication"
        )

    # Hash the supplied API key.
    api_key_hash = hashlib.sha256(
        api_key.strip().encode("utf-8")
    ).hexdigest()

    # Find the registered, active collector.
    collector = db.query(models.Collector).filter(
        models.Collector.api_key_hash == api_key_hash,
        models.Collector.is_active.is_(True)
    ).first()

    if collector is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid or inactive collector"
        )

    return collector


# ==========================================
# CUSTOMER LOGIN
# ==========================================

@app.post("/auth/login", response_model=TokenResponse)
def login(
    request: LoginRequest,
    db: Session = Depends(get_db)
):
    user = authenticate_user(
        db=db,
        customer_id=request.customer_id,
        email=str(request.email),
        password=request.password
    )

    if user is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid customer ID, email or password"
        )

    access_token = create_access_token(
        user_id=user.user_id,
        customer_id=user.customer_id,
        role=user.role
    )

    return {
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": ACCESS_TOKEN_EXPIRE_MINUTES * 60
    }

@app.get("/auth/me")
def get_my_profile(
    current_user: models.User = Depends(get_current_user)
):
    return {
        "user_id": current_user.user_id,
        "customer_id": current_user.customer_id,
        "email": current_user.email,
        "role": current_user.role
    }


# ==========================================
# DATABASE INITIALIZATION
# ==========================================


# ==========================================
# HOME AND HEALTH ENDPOINTS
# ==========================================

@app.get("/")
def home():
    return {
        "message": "Welcome to Telrynox",
        "status": "API is running"
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "application": "Telrynox"
    }



# ==========================================
# SINGLE ANOMALY PREDICTION
# ==========================================

@app.post("/predict", response_model=PredictionResponse)
def predict_anomaly(
    request: PredictionRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):

    result = anomaly_service.predict(request.features)

    saved_alert = create_anomaly_alert(
        db=db,
        prediction_result=result,
        customer_id=current_user.customer_id
    )

    result["alert_id"] = saved_alert.id

    return result


# ==========================================
# BATCH ANOMALY PREDICTION
# ==========================================

@app.post(
    "/predict/batch",
    response_model=BatchPredictionResponse
)
def predict_batch(
    request: BatchPredictionRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    results = []

    for observation in request.observations:

        result = anomaly_service.predict(observation.features)

        saved_alert = create_anomaly_alert(
            db=db,
            prediction_result=result,
            customer_id=current_user.customer_id
        )

        result["alert_id"] = saved_alert.id

        results.append(result)

    anomaly_count = sum(
        result["prediction"] == 1
        for result in results
    )

    normal_count = len(results) - anomaly_count

    return {
        "total_observations": len(results),
        "normal_count": normal_count,
        "anomaly_count": anomaly_count,
        "predictions": results
    }


# ==========================================
# GET ANOMALY ALERTS
# ==========================================

@app.get("/alerts")
def get_alerts(
    limit: int = Query(default=100, ge=1, le=1000),
    anomaly_only: bool = False,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    alerts = get_anomaly_alerts(
        db=db,
        customer_id=current_user.customer_id,
        limit=limit,
        anomaly_only=anomaly_only
    )

    return [
        {
            "id": alert.id,
            "prediction": alert.prediction,
            "anomaly": alert.anomaly,
            "anomaly_score": alert.anomaly_score,
            "threshold": alert.threshold,
            "message": alert.message,
            "created_at": alert.created_at
        }
        for alert in alerts
    ]

# ==========================================
# ALERT STATISTICS
# ==========================================

@app.get("/alerts/stats")
def alert_statistics(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    statistics = get_alert_statistics(
        db=db,
        customer_id=current_user.customer_id
    )

    return statistics



# ==========================================
# SINGLE TELEMETRY INGESTION
# ==========================================

@app.post("/telemetry")
def ingest_telemetry(
    record: TelemetryRecord,
    collector: models.Collector = Depends(authenticate_collector),
    db: Session = Depends(get_db)
):
    # Convert the telemetry record into a dictionary
    telemetry_data = [
        record.model_dump(mode="python")
    ]

    # Update collector activity
    collector.last_seen_at = datetime.now(timezone.utc)

    # Save telemetry under the authenticated collector's customer
    saved_metrics = create_telemetry_metrics(
        db=db,
        telemetry_records=telemetry_data,
        customer_id=collector.customer_id,
        collector_id=collector.collector_id
    )

    return {
        "message": "Telemetry received successfully",
        "status": "accepted",
        "collector_id": collector.collector_id,
        "total_records": len(saved_metrics),
        "telemetry_ids": [
            metric.id for metric in saved_metrics
        ]
    }


# ==========================================
# BATCH TELEMETRY INGESTION
# ==========================================


@app.post("/telemetry/batch")
def ingest_telemetry_batch(
    request: TelemetryBatchRequest,
    collector: models.Collector = Depends(authenticate_collector),
    db: Session = Depends(get_db)
):
    # 1. Verify collector ownership.
    if request.collector_id != collector.collector_id:
        raise HTTPException(
            status_code=403,
            detail="Collector ID does not match authenticated collector"
        )

    # 2. Generate a deterministic payload hash.
    payload = request.model_dump(
        mode="json",
        exclude={"batch_id"}
    )

    canonical_payload = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False
    )

    payload_hash = hashlib.sha256(
        canonical_payload.encode("utf-8")
    ).hexdigest()

    batch_id = str(request.batch_id)

    # 3. Check whether this batch was already processed.
    existing_batch = db.query(models.TelemetryBatch).filter(
        models.TelemetryBatch.collector_id == collector.collector_id,
        models.TelemetryBatch.batch_id == batch_id
    ).first()

    if existing_batch is not None:

        if existing_batch.payload_hash != payload_hash:
            raise HTTPException(
                status_code=409,
                detail="Batch ID already used with a different payload"
            )

        return {
            "message": "Telemetry batch already processed",
            "status": "accepted",
            "duplicate": True,
            "collector_id": collector.collector_id,
            "total_records": existing_batch.total_records,
            "telemetry_ids": existing_batch.telemetry_ids
        }

    # 4. Prepare telemetry database objects.
    metrics = [
        models.TelemetryMetric(
            customer_id=collector.customer_id,
            collector_id=collector.collector_id,
            **record.model_dump(mode="python")
        )
        for record in request.records
    ]

    try:
        # 5. Add telemetry records.
        db.add_all(metrics)

        # Generate database IDs before creating batch registry.
        db.flush()

        telemetry_ids = [
            metric.id for metric in metrics
        ]

        # 6. Register the processed batch.
        batch = models.TelemetryBatch(
            collector_id=collector.collector_id,
            batch_id=batch_id,
            payload_hash=payload_hash,
            total_records=len(metrics),
            telemetry_ids=telemetry_ids
        )

        db.add(batch)

        # Update collector activity in the same transaction.
        collector.last_seen_at = datetime.now(timezone.utc)

        # 7. Commit everything together.
        db.commit()

        return {
            "message": "Telemetry batch stored successfully",
            "status": "accepted",
            "duplicate": False,
            "collector_id": collector.collector_id,
            "total_records": len(metrics),
            "telemetry_ids": telemetry_ids
        }

    except IntegrityError:
        # Another identical request may have inserted the batch
        # while this request was processing.
        db.rollback()

        existing_batch = db.query(models.TelemetryBatch).filter(
            models.TelemetryBatch.collector_id == collector.collector_id,
            models.TelemetryBatch.batch_id == batch_id
        ).first()

        if existing_batch is not None:

            if existing_batch.payload_hash != payload_hash:
                raise HTTPException(
                    status_code=409,
                    detail="Batch ID already used with a different payload"
                )

            return {
                "message": "Telemetry batch already processed",
                "status": "accepted",
                "duplicate": True,
                "collector_id": collector.collector_id,
                "total_records": existing_batch.total_records,
                "telemetry_ids": existing_batch.telemetry_ids
            }

        raise

    except Exception:
        db.rollback()
        raise



# ==========================================
# GET AND FILTER TELEMETRY
# ==========================================

@app.get("/telemetry")
def read_telemetry(
    limit: int = Query(default=100, ge=1, le=1000),
    entity_id: str | None = None,
    metric_name: str | None = None,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    # Validate timezone information
    if start_time and start_time.tzinfo is None:
        raise HTTPException(
            status_code=400,
            detail="start_time must include a timezone"
        )

    if end_time and end_time.tzinfo is None:
        raise HTTPException(
            status_code=400,
            detail="end_time must include a timezone"
        )

    # Validate time range
    if start_time and end_time and start_time > end_time:
        raise HTTPException(
            status_code=400,
            detail="start_time cannot be later than end_time"
        )

    # Retrieve telemetry belonging to the authenticated customer
    metrics = get_telemetry_metrics(
        db=db,
        limit=limit,
        customer_id=current_user.customer_id,
        entity_id=entity_id,
        metric_name=metric_name,
        start_time=start_time,
        end_time=end_time
    )

    return {
        "total_records": len(metrics),

        "filters": {
            "entity_id": entity_id,
            "customer_id": current_user.customer_id,
            "metric_name": metric_name,
            "start_time": (
                start_time.isoformat()
                if start_time else None
            ),
            "end_time": (
                end_time.isoformat()
                if end_time else None
            )
        },

        "telemetry": [
            {
                "id": metric.id,
                "timestamp": metric.timestamp.isoformat(),
                "source_type": metric.source_type,
                "entity_id": metric.entity_id,
                "metric_name": metric.metric_name,
                "metric_value": metric.metric_value,
                "unit": metric.unit,
                "hostname": metric.hostname,
                "tags": metric.tags
            }
            for metric in metrics
        ]
    }

# ==========================================
# WEBSITE MONITORING API
# ==========================================

@app.post(
    "/websites",
    response_model=WebsiteMonitorResponse,
    status_code=201
)

@app.post(
    "/websites",
    response_model=WebsiteMonitorResponse,
    status_code=201
)
def register_website(
    request: WebsiteMonitorCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    """Register a website for the authenticated customer."""

    customer_id = current_user.customer_id
    website_url = str(request.url)

    # Check whether this customer already has this URL.
    existing_monitor = (
        db.query(models.WebsiteMonitor)
        .filter(
            models.WebsiteMonitor.customer_id == customer_id,
            models.WebsiteMonitor.url == website_url
        )
        .first()
    )

    if existing_monitor is not None:

        if existing_monitor.is_active:
            detail = (
                "This website is already being monitored."
            )
        else:
            detail = (
                "An inactive monitor already exists for this URL. "
                "Reactivate the existing monitor instead."
            )

        raise HTTPException(
            status_code=409,
            detail=detail
        )

    try:
        monitor = create_website_monitor(
            db=db,
            customer_id=customer_id,
            monitor_data=request.model_dump()
        )

        return monitor

    except IntegrityError as exc:

        # Handle concurrent duplicate registration attempts.
        constraint_name = getattr(
            getattr(exc.orig, "diag", None),
            "constraint_name",
            None
        )

        if constraint_name == "uq_website_monitors_customer_url":
            raise HTTPException(
                status_code=409,
                detail="This website is already registered."
            ) from exc

        # Do not hide unrelated database errors.
        raise



@app.get(
    "/websites",
    response_model=list[WebsiteMonitorResponse]
)
def list_websites(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    """List websites belonging to the authenticated customer."""

    return get_customer_website_monitors(
        db=db,
        customer_id=current_user.customer_id
    )


@app.get(
    "/websites/{monitor_id}",
    response_model=WebsiteMonitorResponse
)
def get_website(
    monitor_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    """Retrieve one website belonging to the authenticated customer."""

    monitor = get_customer_website_monitor(
        db=db,
        customer_id=current_user.customer_id,
        monitor_id=monitor_id
    )

    if monitor is None:
        raise HTTPException(
            status_code=404,
            detail="Website monitor not found"
        )

    return monitor


@app.delete("/websites/{monitor_id}")
def remove_website(
    monitor_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    """Delete a website belonging to the authenticated customer."""

    monitor = delete_website_monitor(
        db=db,
        customer_id=current_user.customer_id,
        monitor_id=monitor_id
    )

    if monitor is None:
        raise HTTPException(
            status_code=404,
            detail="Website monitor not found"
        )

    return {
        "message": "Website monitor deleted successfully",
        "monitor_id": monitor_id
    }


@app.post(
    "/websites/{monitor_id}/reactivate",
    response_model=WebsiteMonitorResponse
)
def reactivate_website(
    monitor_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    """Reactivate an inactive website monitor."""

    monitor = reactivate_website_monitor(
        db=db,
        customer_id=current_user.customer_id,
        monitor_id=monitor_id
    )

    if monitor is None:
        raise HTTPException(
            status_code=404,
            detail="Website monitor not found"
        )

    return monitor
