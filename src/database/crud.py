
from sqlalchemy.orm import Session

from src.database.models import AnomalyAlert, TelemetryMetric



def create_anomaly_alert(
    db: Session,
    prediction_result: dict,
    customer_id: str
):
    alert = AnomalyAlert(
        customer_id=customer_id,
        prediction=prediction_result["prediction"],
        anomaly=prediction_result["anomaly"],
        anomaly_score=prediction_result["anomaly_score"],
        threshold=prediction_result["threshold"],
        message=prediction_result["message"]
    )

    try:
        db.add(alert)
        db.commit()
        db.refresh(alert)
        return alert

    except Exception:
        db.rollback()
        raise


def get_anomaly_alerts(
    db: Session,
    customer_id: str,
    limit: int = 100,
    anomaly_only: bool = False
):
    query = db.query(AnomalyAlert).filter(
        AnomalyAlert.customer_id == customer_id
    )

    if anomaly_only:
        query = query.filter(
            AnomalyAlert.anomaly.is_(True)
        )

    return (
        query
        .order_by(AnomalyAlert.created_at.desc())
        .limit(limit)
        .all()
    )


def get_alert_statistics(
    db: Session,
    customer_id: str
):
    customer_alerts = db.query(AnomalyAlert).filter(
        AnomalyAlert.customer_id == customer_id
    )

    total_predictions = customer_alerts.count()

    total_anomalies = (
        customer_alerts
        .filter(AnomalyAlert.anomaly.is_(True))
        .count()
    )

    total_normal = total_predictions - total_anomalies

    anomaly_percentage = (
        (total_anomalies / total_predictions) * 100
        if total_predictions > 0
        else 0
    )

    return {
        "total_predictions": total_predictions,
        "total_anomalies": total_anomalies,
        "total_normal": total_normal,
        "anomaly_percentage": round(anomaly_percentage, 2)
    }


def create_telemetry_metrics(
    db: Session,
    telemetry_records: list[dict],
    customer_id: str,
    collector_id: str
):

    metrics = [
        TelemetryMetric(
            customer_id=customer_id,
            collector_id=collector_id,
            timestamp=record["timestamp"],
            source_type=record["source_type"],
            entity_id=record["entity_id"],
            metric_name=record["metric_name"],
            metric_value=record["metric_value"],
            unit=record["unit"],
            hostname=record.get("hostname"),
            tags=record.get("tags", {})
        )
        for record in telemetry_records
    ]

    try:
        db.add_all(metrics)
        db.commit()

        for metric in metrics:
            db.refresh(metric)

        return metrics

    except Exception:
        db.rollback()
        raise


from datetime import datetime

def get_telemetry_metrics(
    db: Session,
    customer_id: str,
    limit: int = 100,
    entity_id: str | None = None,
    metric_name: str | None = None,
    start_time: datetime | None = None,
    end_time: datetime | None = None
):
    # Start with customer-specific records only
    query = db.query(TelemetryMetric).filter(
        TelemetryMetric.customer_id == customer_id
    )

    # Filter by monitored entity
    if entity_id:
        query = query.filter(
            TelemetryMetric.entity_id == entity_id
        )

    # Filter by metric
    if metric_name:
        query = query.filter(
            TelemetryMetric.metric_name == metric_name
        )

    # Filter by starting timestamp
    if start_time:
        query = query.filter(
            TelemetryMetric.timestamp >= start_time
        )

    # Filter by ending timestamp
    if end_time:
        query = query.filter(
            TelemetryMetric.timestamp <= end_time
        )

    # Newest records first
    return (
        query
        .order_by(TelemetryMetric.timestamp.desc())
        .limit(limit)
        .all()
    )
