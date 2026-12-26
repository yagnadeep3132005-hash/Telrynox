
from sqlalchemy import Column, Integer, Boolean, Float, Text, DateTime
from sqlalchemy.sql import func

from src.database.connection import Base


class AnomalyAlert(Base):

    __tablename__ = "anomaly_alerts"

    id = Column(Integer, primary_key=True, index=True)

    prediction = Column(Integer, nullable=False)

    anomaly = Column(Boolean, nullable=False)

    anomaly_score = Column(Float, nullable=False)

    threshold = Column(Float, nullable=False)

    message = Column(Text, nullable=False)

    created_at = Column(
        DateTime,
        server_default=func.now()
    )
