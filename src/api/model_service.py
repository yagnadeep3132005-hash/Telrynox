
import joblib
import numpy as np
from pathlib import Path
import pandas as pd

# Locate the project root
PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Saved champion model
MODEL_PATH = PROJECT_ROOT / "models" / "isolation_forest.pkl"


class AnomalyDetectionService:

    def __init__(self):

        # Load the saved dictionary
        saved_artifact = joblib.load(MODEL_PATH)

        # Extract the actual model and threshold
        self.model = saved_artifact["model"]
        self.threshold = -float(saved_artifact["threshold"])
        self.model_name = saved_artifact["model_name"]

        print(f"{self.model_name} loaded successfully!")
        print("Expected features:", self.model.n_features_in_)
        print("Selected threshold:", self.threshold)

    def predict(self, features):

        # Convert features into a 2D numerical array
        feature_array = pd.DataFrame(
            [features],
            columns=self.model.feature_names_in_
        )

        # Validate feature count
        if feature_array.shape[1] != self.model.n_features_in_:
            raise ValueError(
                f"Expected {self.model.n_features_in_} features, "
                f"received {feature_array.shape[1]}"
            )

        # Calculate anomaly score
        anomaly_score = float(
            self.model.decision_function(feature_array)[0]
        )

        # Apply the saved operational threshold
        is_anomaly = anomaly_score < self.threshold

        return {
            "prediction": 1 if is_anomaly else 0,
            "anomaly": bool(is_anomaly),
            "anomaly_score": anomaly_score,
            "threshold": self.threshold,
            "message": (
                "Anomaly detected"
                if is_anomaly
                else "Normal behaviour"
            )
        }


# Create the prediction service
anomaly_service = AnomalyDetectionService()
