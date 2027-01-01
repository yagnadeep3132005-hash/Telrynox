
# MLflow Verification and Model Integration

## 1. Overview

This document records the MLflow configuration, model artifact verification, experiment tracking audit, and API evaluation performed for the Telrynox anomaly detection system.

The objective was to verify that:

- MLflow can load the trained Isolation Forest model.
- The model artifact is compatible with the existing Joblib model.
- The original model-training experiment and runs are accessible.
- The API evaluation pipeline produces consistent predictions.
- The operational anomaly threshold is applied correctly.

## 2. MLflow Environment

| Property | Verified value |
|---|---|
| MLflow version | 3.19.0 |
| Tracking backend | SQLite |
| Tracking database | `mlflow.db` |
| Experiment | `Telrynox_Anomaly_Detection_Final` |
| Experiment ID | `2` |
| Model type | IsolationForest |
| Expected features | 30 |

The active tracking URI reported by MLflow was:

`sqlite:///C%3A/Users/yagna/Telrynox/mlflow.db`

The model was successfully loaded using the MLflow model-ID URI:

`models:/m-27c1c44570394f638ebdec4171759f3d`

The loaded model was confirmed to be an IsolationForest with 30 expected features.

## 3. Experiment and Run Verification

The SQLite tracking database contained two active experiments:

| Experiment | ID | Runs |
|---|---:|---:|
| Telrynox_Anomaly_Detection_Final | 2 | 3 |
| Default | 0 | 0 |

All three model-training runs were successfully retrieved.

### 3.1 Isolation Forest

- Run ID: `c13175cb73504f649f63b4d5b842d9fd`
- Status: FINISHED
- Model: Isolation Forest

Parameters:

| Parameter | Value |
|---|---|
| n_estimators | 300 |
| max_samples | 0.8 |
| threshold | -0.006579159360283582 |

Recorded metrics:

| Metric | Value |
|---|---:|
| Precision | 0.294695 |
| Recall | 0.936154 |
| F1 score | 0.448276 |
| F2 score | 0.652219 |
| Accuracy | 0.782022 |

### 3.2 Local Outlier Factor

- Run ID: `ac3e5b57cfbd480bb10cb20836a87dff`
- Status: FINISHED

Parameters:

| Parameter | Value |
|---|---|
| n_neighbors | 10 |
| algorithm | auto |
| novelty | True |
| threshold | 0.11011244652069041 |

Recorded metrics:

| Metric | Value |
|---|---:|
| Precision | 0.303461 |
| Recall | 0.872309 |
| F1 score | 0.450278 |
| F2 score | 0.634449 |
| Accuracy | 0.798525 |

### 3.3 One-Class SVM

- Run ID: `b7df1a2bba994305baf4993b2e28cfe3`
- Status: FINISHED

Parameters:

| Parameter | Value |
|---|---|
| nu | 0.15 |
| gamma | scale |
| kernel | rbf |
| threshold | 48.795962630913436 |

Recorded metrics:

| Metric | Value |
|---|---:|
| Precision | 0.297174 |
| Recall | 0.921307 |
| F1 score | 0.449393 |
| F2 score | 0.648787 |
| Accuracy | 0.786447 |

The Isolation Forest source run was successfully retrieved using its run ID. Its recorded experiment ID, status, parameters, and metrics were accessible.

## 4. Model Artifact Verification

Two model artifacts were compared:

1. The existing Joblib model loaded by `src/api/model_service.py`.
2. The Isolation Forest model loaded from the MLflow artifact directory.

Both models were evaluated against:

`data/processed/holdout/x_holdout.csv`

Verification results:

| Check | Result |
|---|---|
| Joblib model class | IsolationForest |
| MLflow model class | IsolationForest |
| Expected features | 30 |
| Maximum score difference | 0.0 |
| Scores identical | True |
| Predictions identical | True |
| Joblib anomaly count | 4,279 |
| MLflow anomaly count | 4,279 |

The MLflow and Joblib models produced identical decision scores and identical operational predictions across the holdout observations.

## 5. Anomaly Threshold and Score Orientation

The original training workflow calculated anomaly-oriented scores by negating the native Isolation Forest decision function:

`anomaly_scores = -model.decision_function(X)`

The selected threshold was:

`-0.006579159360283582`

The original operational classification logic used:

`anomaly_scores >= selected_threshold`

The API currently uses the native Isolation Forest decision function and reverses the threshold sign:

`api_threshold = -stored_threshold`

Therefore:

`api_threshold = 0.006579159360283582`

The API classification logic is:

`decision_scores < api_threshold`

These two approaches are mathematically equivalent except for the exact equality boundary:

- Original logic: `-decision_score >= -0.006579159360283582`
- API logic: `decision_score < 0.006579159360283582`

The threshold sign conversion is intentional and must not be removed without updating the classification logic accordingly.

**Important:** The API currently returns the native Isolation Forest decision score under the response field `anomaly_score`. Lower native scores indicate greater anomaly likelihood. The field name should not be interpreted as meaning that larger values always indicate greater anomaly likelihood.

## 6. End-to-End API Evaluation

The following command was executed successfully:

`python -m src.evaluation.evaluate_api`

### Feature order verification

The evaluation confirmed:

`CSV columns match model columns: True`

### Model artifact comparison

| Check | Result |
|---|---|
| Predictions identical | True |
| Maximum score difference | 0.0 |

### Holdout evaluation

Total observations: 14,240

Confusion matrix:

| | Predicted Normal | Predicted Anomaly |
|---|---:|---:|
| Actual Normal | 9,875 | 3,018 |
| Actual Anomaly | 86 | 1,261 |

Performance metrics:

| Metric | Value |
|---|---:|
| Precision | 0.294695 |
| Recall | 0.936154 |
| F1 score | 0.448276 |
| F2 score | 0.652219 |
| Accuracy | 0.782022 |

The evaluation metrics match the Isolation Forest metrics recorded in the MLflow source run.

### Interpretation

The model detects a high proportion of actual anomalies, achieving approximately 93.62% recall.

However, precision is approximately 29.47%, indicating that a substantial number of normal observations are classified as anomalies.

This is an important consideration for future intelligent alert management. Telrynox will need mechanisms to reduce false alerts while preserving the model's anomaly detection capability.

## 7. Existing Tracking Store Considerations

An earlier inspection of the `mlruns` directory identified legacy experiment directories without their expected `meta.yaml` files.

However, the SQLite tracking database successfully exposed:

- The final anomaly detection experiment.
- All three completed training runs.
- Their parameters and evaluation metrics.
- The Isolation Forest source run associated with the MLflow model.

The MLflow model artifact was also successfully loaded using both its local artifact path and its model-ID URI.

The legacy directories have not been deleted or migrated as part of this verification.

## 8. Verification Summary

| Verification | Status |
|---|---|
| MLflow model artifact loading | PASS |
| MLflow model-ID URI loading | PASS |
| SQLite experiment retrieval | PASS |
| Three training runs retrieved | PASS |
| Isolation Forest source run retrieval | PASS |
| Joblib and MLflow score equivalence | PASS |
| Joblib and MLflow prediction equivalence | PASS |
| API feature order validation | PASS |
| End-to-end holdout evaluation | PASS |

## 9. Conclusion

The MLflow Isolation Forest model is compatible with the existing Joblib model and the current API evaluation pipeline.

The model artifact, model-ID URI, SQLite experiment records, source run, feature order, decision scores, operational predictions, and holdout evaluation were successfully verified.

The core MLflow model integration verification is therefore complete.

Further production API endpoint testing and real infrastructure telemetry model training remain separate validation tasks.
