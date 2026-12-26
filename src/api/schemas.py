
from pydantic import BaseModel, Field
from typing import List


class PredictionRequest(BaseModel):
    features: List[float] = Field(
        ...,
        min_length=30,
        max_length=30,
        description="Exactly 30 numerical features"
    )


class PredictionResponse(BaseModel):
    prediction: int
    anomaly: bool
    anomaly_score: float
    threshold: float
    message: str
    alert_id: int


class BatchPredictionRequest(BaseModel):
    observations: List[PredictionRequest] = Field(
        ...,
        min_length=1,
        max_length=100
    )


class BatchPredictionResponse(BaseModel):
    total_observations: int
    normal_count: int
    anomaly_count: int
    predictions: List[PredictionResponse]
