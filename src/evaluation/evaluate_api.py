import mlflow.sklearn
import pandas as pd

from pathlib import Path

from sklearn.metrics import (
    confusion_matrix,
    classification_report,
    precision_score,
    recall_score,
    f1_score,
    fbeta_score,
    accuracy_score
)

from src.api.model_service import anomaly_service


# ==========================================
# 1. PROJECT PATH
# ==========================================

PROJECT_ROOT = Path(__file__).resolve().parents[2]


# ==========================================
# 2. LOAD HOLDOUT DATASET
# ==========================================

x_holdout = pd.read_csv(
    PROJECT_ROOT / "data" / "processed" / "holdout" / "x_holdout.csv"
)

y_holdout = pd.read_csv(
    PROJECT_ROOT / "data" / "processed" / "holdout" / "y_holdout.csv"
).iloc[:, 0]


# ==========================================
# 3. VERIFY FEATURE ORDER
# ==========================================

print("\nFEATURE ORDER CHECK")

print(
    "CSV columns match model columns:",
    list(x_holdout.columns)
    == list(anomaly_service.model.feature_names_in_)
)


# ==========================================
# 4. LOAD MODEL FROM MLFLOW
# ==========================================

mlflow_model = mlflow.sklearn.load_model(
    "models:/m-27c1c44570394f638ebdec4171759f3d"
)


# ==========================================
# 5. COMPARE MODEL ARTIFACTS
# ==========================================

# Scores from local pickle model
pickle_scores = anomaly_service.model.decision_function(
    x_holdout
)

# Scores from MLflow model
mlflow_scores = mlflow_model.decision_function(
    x_holdout
)

# Apply the same operational threshold
pickle_predictions = (
    pickle_scores < anomaly_service.threshold
).astype(int)

mlflow_predictions = (
    mlflow_scores < anomaly_service.threshold
).astype(int)


print("\nMODEL ARTIFACT COMPARISON")
print("=" * 45)

print(
    "Predictions identical:",
    (pickle_predictions == mlflow_predictions).all()
)

print(
    "Maximum score difference:",
    abs(pickle_scores - mlflow_scores).max()
)


# ==========================================
# 6. EVALUATE LOCAL API MODEL
# ==========================================

y_pred = pickle_predictions

print("\nTELRYNOX - API MODEL EVALUATION")
print("=" * 45)

print("Observations:", len(y_holdout))

print("\nConfusion Matrix:")

print(
    confusion_matrix(
        y_holdout,
        y_pred,
        labels=[0, 1]
    )
)


# ==========================================
# 7. CLASSIFICATION REPORT
# ==========================================

print("\nClassification Report:")

print(
    classification_report(
        y_holdout,
        y_pred,
        labels=[0, 1],
        target_names=["Normal", "Anomaly"]
    )
)


# ==========================================
# 8. PERFORMANCE METRICS
# ==========================================

print("\nPerformance Metrics:")

print(
    "Precision:",
    precision_score(y_holdout, y_pred)
)

print(
    "Recall:",
    recall_score(y_holdout, y_pred)
)

print(
    "F1 Score:",
    f1_score(y_holdout, y_pred)
)

print(
    "F2 Score:",
    fbeta_score(y_holdout, y_pred, beta=2)
)

print(
    "Accuracy:",
    accuracy_score(y_holdout, y_pred)
)