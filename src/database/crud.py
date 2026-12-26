
from sqlalchemy.orm import Session

from src.database.models import AnomalyAlert


def create_anomaly_alert(db: Session, prediction_result: dict):

    alert = AnomalyAlert(
        prediction=prediction_result["prediction"],
        anomaly=prediction_result["anomaly"],
        anomaly_score=prediction_result["anomaly_score"],
        threshold=prediction_result["threshold"],
        message=prediction_result["message"]
    )

    db.add(alert)
    db.commit()
    db.refresh(alert)

    return alert



def get_anomaly_alerts(
    db: Session,
    limit: int = 100,
    anomaly_only: bool = False
):

    query = db.query(AnomalyAlert)

    # Filter only anomaly records when requested
    if anomaly_only:
        query = query.filter(AnomalyAlert.anomaly == True)

    return (
        query
        .order_by(AnomalyAlert.created_at.desc())
        .limit(limit)
        .all()
    )


def get_alert_statistics(db: Session):

    total_predictions = db.query(AnomalyAlert).count()

    total_anomalies = (
        db.query(AnomalyAlert)
        .filter(AnomalyAlert.anomaly == True)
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
