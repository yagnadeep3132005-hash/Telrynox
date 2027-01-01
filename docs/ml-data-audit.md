# Telrynox ML Data and Model Audit

**Stage:** 4 — Feature engineering and ML
**Audit step:** 4.1 — Dataset and model compatibility
**Status:** Investigation completed; documentation pending verification and Git commit.

## 1. Purpose

This document records the investigation of the existing Server Machine Dataset (SMD), the processed training data, and the saved Isolation Forest model.

The objective is to understand the existing ML pipeline before designing feature engineering and anomaly detection for actual Telrynox infrastructure telemetry.

## 2. Original SMD dataset

Dataset location:

`data/raw/ServerMachineDataset/`

The dataset contains four directories:

- `train`
- `test`
- `test_label`
- `interpretation_label`

The training directory contains 28 machine files.

### 2.1 Initial machine experiment

The existing EDA notebook selects the first alphabetically sorted training file:

`machine-1-1.txt`

Verified properties:

| Property | Value |
|---|---:|
| Original training observations | 28,479 |
| Original features | 38 |
| Constant columns removed | 8 |
| Retained features | 30 |
| Processed training shape | 28,479 x 30 |
| Processed test shape | 28,479 x 30 |
| Test label observations | 28,479 |

The eight constant columns are:

`[4, 7, 16, 17, 26, 28, 36, 37]`

The remaining feature columns are:

`0, 1, 2, 3, 5, 6, 8, 9, 10, 11, 12, 13, 14, 15, 18, 19, 20, 21, 22, 23, 24, 25, 27, 29, 30, 31, 32, 33, 34, 35`

The notebook uses the training data to identify constant columns and applies the same column selection to the test data.

## 3. Anomaly labels

For `machine-1-1.txt`, the test label distribution is:

| Class | Observations | Percentage |
|---|---:|---:|
| Normal | 25,785 | 90.54% |
| Anomaly | 2,694 | 9.46% |
| Total | 28,479 | 100% |

The test observations and labels have matching row counts.

## 4. Audit across all 28 machines

All 28 machine files were inspected.

Findings:

- All 28 test files have matching row counts with their corresponding test-label files.
- The number of retained features after removing constant columns varies between 28 and 36.
- Training and test row counts are not always identical across machines.
- Some machines have substantially different anomaly percentages.

Examples:

| Machine | Retained features | Anomalies |
|---|---:|---:|
| machine-1-1 | 30 | 2,694 |
| machine-1-2 | 33 | 542 |
| machine-1-3 | 34 | 817 |
| machine-2-2 | 31 | 2,833 |
| machine-3-3 | 36 | 632 |
| machine-3-5 | 28 | 426 |

### Important implication

The 28 machine datasets must not be combined by blindly matching numerical column positions.

A common feature representation and feature-semantic compatibility must be investigated before multi-machine training.

## 5. Existing Isolation Forest artifact

Artifact location:

`models/isolation_forest.pkl`

Verified artifact keys:

- `model`
- `threshold`
- `model_name`

Verified model properties:

| Property | Value |
|---|---|
| Model type | IsolationForest |
| Expected input features | 30 |
| Model name | Isolation Forest |
| Number of estimators | 300 |
| Maximum samples | 0.8 |
| Contamination | auto |
| Random state | 42 |
| Saved threshold | -0.006579159360283582 |

The saved model feature names match the retained 30 feature columns from the initial machine experiment.

## 6. Deliberate anomaly-score sign conversion

The existing training pipeline deliberately reverses the Isolation Forest decision scores:

`anomaly_scores = -model.decision_function(X)`

This establishes an anomaly-oriented score convention:

- Higher reversed scores indicate greater anomaly likelihood.
- Lower reversed scores indicate greater normality.

The threshold is selected using validation data and the F2 optimisation process.

The training notebook applies the threshold to reversed scores using:

`reversed_score >= selected_threshold`

The API uses the original decision score and reverses the saved threshold:

`self.threshold = -float(saved_artifact["threshold"])`

It then uses:

`anomaly_score < self.threshold`

This sign conversion is intentional and must be preserved when maintaining the existing model.

**Boundary detail:** The training comparison uses `>=`, whereas the API comparison uses `<` after reversing the threshold. They are equivalent away from an exact threshold tie; equality is a boundary case that should be standardized and tested during future model-serving validation.

## 7. SMD benchmark and Telrynox production telemetry

The existing SMD model was trained using a 30-column numerical feature representation from `machine-1-1.txt`.

Telrynox collectors produce different infrastructure metrics, including:

- Windows and Linux CPU, memory, disk and network measurements.
- Docker container resource and restart metrics.
- Kubernetes node, pod and deployment health metrics.
- Cloud infrastructure measurements.

These telemetry metrics must not be assumed to correspond directly to the numerical SMD columns.

The recommended design is to maintain two complementary tracks:

### Track A — SMD benchmark

- Preserve the existing 30-feature experiment.
- Preserve existing model artifacts and evaluation results.
- Investigate safe multi-machine benchmark preparation.
- Use the benchmark to compare anomaly detection approaches.

### Track B — Telrynox production ML

- Build source-aware feature engineering for actual collector telemetry.
- Establish suitable training and evaluation data.
- Investigate normal and anomalous infrastructure behaviour.
- Train and evaluate models using compatible production feature representations.

The existing SMD model must not receive raw collector metrics without a validated feature transformation.

## 8. Known limitations and open questions

1. The semantic definitions of all SMD numerical feature positions have not yet been established.
2. Feature compatibility across all 28 machines has not yet been established.
3. The existing model's compatibility with real Telrynox collector telemetry has not been established.
4. Current collector samples do not, by themselves, provide verified anomaly labels for production model training.
5. Synthetic anomaly generation and additional representative telemetry may need to be investigated.
6. The existing API threshold boundary convention should be covered by a dedicated test.

## 9. Conclusion

The initial SMD experiment and existing Isolation Forest artifact have a verified 30-feature relationship.

All 28 machine test files have matching test-label row counts, but their retained feature counts differ.

The existing model and its deliberate anomaly-score sign conversion should be preserved.

The next development work should establish a source-aware production feature pipeline for Telrynox infrastructure telemetry without breaking the existing SMD benchmark.

---

**Document status:** Audit findings recorded.
**Git status:** Not yet committed.
