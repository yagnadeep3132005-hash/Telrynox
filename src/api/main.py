
from fastapi import FastAPI, Depends
from sqlalchemy.orm import Session

from src.api.schemas import (
    PredictionRequest,
    PredictionResponse,
    BatchPredictionRequest,
    BatchPredictionResponse
)

from src.api.model_service import anomaly_service

from src.database.connection import get_db
from src.database.crud import (
    create_anomaly_alert,
    get_anomaly_alerts,
    get_alert_statistics
)


# Create the FastAPI application
app = FastAPI(
    title="Telrynox API",
    description="AI-powered infrastructure anomaly detection platform",
    version="1.0.0"
)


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


@app.post("/predict", response_model=PredictionResponse)
def predict_anomaly(
    request: PredictionRequest,
    db: Session = Depends(get_db)
):

    # Generate prediction
    result = anomaly_service.predict(request.features)

    # Save prediction in PostgreSQL
    saved_alert = create_anomaly_alert(db, result)

    # Add database ID to response
    result["alert_id"] = saved_alert.id

    return result


@app.post(
    "/predict/batch",
    response_model=BatchPredictionResponse
)
def predict_batch(
    request: BatchPredictionRequest,
    db: Session = Depends(get_db)
):

    results = []

    # Process each observation
    for observation in request.observations:

        # Generate prediction
        result = anomaly_service.predict(observation.features)

        # Save prediction in PostgreSQL
        saved_alert = create_anomaly_alert(db, result)

        # Include database ID
        result["alert_id"] = saved_alert.id

        results.append(result)

    anomaly_count = sum(
        result["prediction"] == 1 for result in results
    )

    normal_count = len(results) - anomaly_count

    return {
        "total_observations": len(results),
        "normal_count": normal_count,
        "anomaly_count": anomaly_count,
        "predictions": results
    }



@app.get("/alerts")
def get_alerts(
    limit: int = 100,
    anomaly_only: bool = False,
    db: Session = Depends(get_db)
):

    alerts = get_anomaly_alerts(
        db=db,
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


@app.get("/alerts/stats")
def alert_statistics(
    db: Session = Depends(get_db)
):

    statistics = get_alert_statistics(db)

    return statistics
