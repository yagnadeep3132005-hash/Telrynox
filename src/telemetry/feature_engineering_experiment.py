
import pandas as pd

from src.telemetry.feature_engineering import (
    create_telemetry_features,
    check_telemetry_quality
)


# 1. Load telemetry
df = pd.read_csv("data/telemetry/server_telemetry.csv")

print("Original telemetry shape:", df.shape)


# 2. Check original data quality
check_telemetry_quality(df)


# 3. Keep only actual server telemetry
df = df[df["entity_id"] == "Yagnadeepsinh"].copy()

print("\nActual server telemetry shape:", df.shape)


# 4. Check actual server data quality
check_telemetry_quality(df)


# 5. Generate engineered features
features_df = create_telemetry_features(
    df,
    window=5,
    max_gap_seconds=30
)


# 6. Display results
print("\n========== FEATURE ENGINEERING RESULTS ==========")

print("Engineered telemetry shape:", features_df.shape)

print("\nAvailable features:")
print(features_df.columns.tolist())

print("\nFirst five observations:")
print(features_df.head())

print("\nMissing values:")
print(features_df.isnull().sum())

print("\n=================================================")


# 7. Session analysis
print("\n========== SESSION ANALYSIS ==========")

print("\nObservations per session:")

print(
    features_df["session_id"]
    .value_counts()
    .sort_index()
)


# 8. Missing network throughput by session
network_columns = [
    "network_upload_bytes_per_sec",
    "network_download_bytes_per_sec"
]

print("\nMissing network throughput by session:")

missing_by_session = (
    features_df.groupby("session_id")[network_columns]
    .agg(lambda column: column.isna().sum())
)

print(missing_by_session)


# 9. Display rows with missing network throughput
print("\nRows with missing network throughput:")

missing_network_rows = features_df.loc[
    features_df[network_columns].isna().any(axis=1),
    [
        "timestamp",
        "session_id",
        "network_upload_bytes_per_sec",
        "network_download_bytes_per_sec"
    ]
]

print(missing_network_rows.to_string(index=False))


# 10. Session summary
print("\nSession summary:")

session_summary = (
    features_df.groupby("session_id")
    .agg(
        observations=("timestamp", "count"),
        start_time=("timestamp", "min"),
        end_time=("timestamp", "max")
    )
)

print(session_summary)


print("\n======================================")
