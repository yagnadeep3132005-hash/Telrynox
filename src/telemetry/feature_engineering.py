
import json

import pandas as pd


def check_telemetry_quality(df):

    print("\n========== TELEMETRY DATA QUALITY ==========")

    print("\nTotal records:", len(df))
    print("Unique entities:", df["entity_id"].nunique())

    print("\nMissing values:")
    print(df.isnull().sum())

    # Convert dictionary tags into a stable string for duplicate checking.
    duplicate_check = df.copy()

    duplicate_check["tags"] = duplicate_check["tags"].apply(
        lambda value: json.dumps(value, sort_keys=True, default=str)
        if isinstance(value, dict)
        else str(value)
    )

    # Include complete resource identity when checking duplicates.
    duplicate_columns = [
        "timestamp",
        "source_type",
        "entity_id",
        "hostname",
        "metric_name",
        "tags"
    ]

    duplicates = duplicate_check.duplicated(
        duplicate_columns
    ).sum()

    print("\nDuplicate observations:", duplicates)

    print("\nAvailable metrics:")
    print(df["metric_name"].value_counts())

    print("\n============================================")


def create_telemetry_features(
    df: pd.DataFrame,
    window: int = 5,
    max_gap_seconds: int = 30
) -> pd.DataFrame:

    """
    Convert long-format telemetry into wide format,
    aggregate interface-level network metrics,
    and calculate source-aware rolling statistical features.
    """

    # 1. Validate required columns
    required_columns = [
        "timestamp",
        "entity_id",
        "source_type",
        "metric_name",
        "metric_value",
        "hostname",
        "tags"
    ]

    missing_columns = [
        col for col in required_columns if col not in df.columns
    ]

    if missing_columns:
        raise ValueError(f"Missing columns: {missing_columns}")

    # 2. Work on a copy
    data = df.copy()

    # 3. Convert data types
    data["timestamp"] = pd.to_datetime(
        data["timestamp"],
        utc=True
    )

    data["metric_value"] = pd.to_numeric(
        data["metric_value"],
        errors="raise"
    )

    # 4. Check duplicates using complete resource identity
    def normalize_tags(value):

        if isinstance(value, dict):
            return json.dumps(
                value,
                sort_keys=True,
                default=str
            )

        if value is None or value is pd.NA:
            return "{}"

        if isinstance(value, float) and pd.isna(value):
            return "{}"

        return str(value)

    duplicate_check = data.copy()

    duplicate_check["tags"] = (
        duplicate_check["tags"].apply(normalize_tags)
    )

    duplicate_rows = duplicate_check.duplicated(
        [
            "timestamp",
            "source_type",
            "entity_id",
            "hostname",
            "metric_name",
            "tags"
        ]
    )

    if duplicate_rows.any():
        raise ValueError(
            "Duplicate telemetry observations found."
        )

    # 5. Aggregate interface-level network metrics
    network_metrics = [
        "network_bytes_sent",
        "network_bytes_received",
        "network_upload_bytes_per_sec",
        "network_download_bytes_per_sec"
    ]

    network_data = data[
        data["metric_name"].isin(network_metrics)
    ].copy()

    server_data = data[
        ~data["metric_name"].isin(network_metrics)
    ].copy()

    if not network_data.empty:

        network_data = (
            network_data.groupby(
                [
                    "timestamp",
                    "entity_id",
                    "source_type",
                    "hostname",
                    "metric_name"
                ],
                as_index=False,
                dropna=False
            )["metric_value"]
            .sum()
        )

    # 6. Combine server-level and aggregated network metrics
    data_for_pivot = pd.concat(
        [
            server_data,
            network_data
        ],
        ignore_index=True
    )

    # 7. Convert long format to wide format
    wide = data_for_pivot.pivot(
        index=[
            "timestamp",
            "entity_id",
            "source_type",
            "hostname"
        ],
        columns="metric_name",
        values="metric_value"
    ).reset_index()

    wide.columns.name = None

    # 8. Define complete telemetry resource identity
    resource_identity = [
        "source_type",
        "entity_id",
        "hostname"
    ]

    # 9. Sort observations by resource and timestamp
    wide = wide.sort_values(
        resource_identity + ["timestamp"]
    ).reset_index(drop=True)

    # 10. Identify separate collection sessions per resource
    time_gaps = (
        wide.groupby(
            resource_identity,
            dropna=False
        )["timestamp"]
        .diff()
        .dt.total_seconds()
    )

    wide["session_id"] = (
        time_gaps.gt(max_gap_seconds)
        .groupby(
            [
                wide[col]
                for col in resource_identity
            ],
            dropna=False
        )
        .cumsum()
    )

    # 11. Calculate rolling statistical features
    metrics = [
        "cpu_usage",
        "memory_usage",
        "disk_usage",
        "network_upload_bytes_per_sec",
        "network_download_bytes_per_sec"
    ]

    for metric in metrics:

        if metric in wide.columns:

            groups = wide.groupby(
                resource_identity + ["session_id"],
                sort=False,
                dropna=False
            )

            wide[f"{metric}_rolling_mean"] = (
                groups[metric].transform(
                    lambda s: s.rolling(
                        window=window,
                        min_periods=1
                    ).mean()
                )
            )

            wide[f"{metric}_rolling_max"] = (
                groups[metric].transform(
                    lambda s: s.rolling(
                        window=window,
                        min_periods=1
                    ).max()
                )
            )

    # 12. Calculate rolling volatility
    for metric in [
        "cpu_usage",
        "memory_usage"
    ]:

        if metric in wide.columns:

            groups = wide.groupby(
                resource_identity + ["session_id"],
                sort=False,
                dropna=False
            )

            wide[f"{metric}_rolling_std"] = (
                groups[metric].transform(
                    lambda s: s.rolling(
                        window=window,
                        min_periods=2
                    ).std()
                )
            )

    # 13. Calculate changes between observations
    for metric in [
        "cpu_usage",
        "memory_usage"
    ]:

        if metric in wide.columns:

            groups = wide.groupby(
                resource_identity + ["session_id"],
                sort=False,
                dropna=False
            )

            wide[f"{metric}_change"] = (
                groups[metric].diff()
            )

    # 14. CPU spike indicator
    if "cpu_usage" in wide.columns:

        wide["cpu_spike"] = (
            wide["cpu_usage"] >= 80
        ).astype(int)

    # 15. Memory growth indicator
    if "memory_usage_change" in wide.columns:

        wide["memory_growth"] = (
            wide["memory_usage_change"]
            .gt(0)
            .astype("Int64")
        )

        wide.loc[
            wide["memory_usage_change"].isna(),
            "memory_growth"
        ] = pd.NA

    return wide
