
import pandas as pd
import numpy as np
import requests

from sklearn.metrics import (
    confusion_matrix,
    classification_report,
    precision_score,
    recall_score,
    f1_score,
    fbeta_score,
    accuracy_score
)

# ----------------------------------
# 1. Load holdout dataset
# ----------------------------------

x_holdout = pd.read_csv(
    "data/processed/holdout/x_holdout.csv"
)

y_holdout = pd.read_csv(
    "data/processed/holdout/y_holdout.csv"
).iloc[:, 0]

print("Holdout dataset loaded!")
print("Total observations:", len(x_holdout))

# ----------------------------------
# 2. API configuration
# ----------------------------------

API_URL = "http://localhost:8000/predict/batch"
BATCH_SIZE = 100

all_predictions = []

# ----------------------------------
# 3. Send observations to Docker API
# ----------------------------------

for start in range(0, len(x_holdout), BATCH_SIZE):

    end = min(start + BATCH_SIZE, len(x_holdout))

    batch = x_holdout.iloc[start:end]

    observations = [
        {"features": row}
        for row in batch.values.tolist()
    ]

    payload = {
        "observations": observations
    }

    response = requests.post(
        API_URL,
        json=payload,
        timeout=60
    )

    response.raise_for_status()

    result = response.json()

    batch_predictions = [
        item["prediction"]
        for item in result["predictions"]
    ]

    all_predictions.extend(batch_predictions)

    print(
        f"Processed {end}/{len(x_holdout)} observations"
    )

# ----------------------------------
# 4. Calculate evaluation metrics
# ----------------------------------

y_pred = np.array(all_predictions)

print("\n========== DOCKER API EVALUATION ==========")

print("Total observations:", len(y_pred))

print("\nConfusion Matrix:")
print(confusion_matrix(y_holdout, y_pred))

print("\nPrecision:", precision_score(y_holdout, y_pred))
print("Recall:", recall_score(y_holdout, y_pred))
print("F1 Score:", f1_score(y_holdout, y_pred))
print("F2 Score:", fbeta_score(y_holdout, y_pred, beta=2))
print("Accuracy:", accuracy_score(y_holdout, y_pred))

print("\nClassification Report:")
print(classification_report(y_holdout, y_pred))
