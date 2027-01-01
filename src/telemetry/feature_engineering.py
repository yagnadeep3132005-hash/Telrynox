
import ast
import json

import numpy as np
import pandas as pd


def parse_tags(value):
    """Safely convert telemetry tags into a dictionary."""

    if isinstance(value, dict):
        return value

    if value is None or value is pd.NA:
        return {}

    if isinstance(value, float) and pd.isna(value):
        return {}

    if isinstance(value, str):
        if not value.strip():
            return {}

        # First try standard JSON.
        try:
            parsed = json.loads(value)
            if isinstance(parsed, dict):
                return parsed
        except (ValueError, TypeError):
            pass

        # CSV files may contain Python dictionary representations.
        try:
            parsed = ast.literal_eval(value)
            if isinstance(parsed, dict):
                return parsed
        except (ValueError, SyntaxError):
            pass

    return {}


def normalize_tags(value):
    """Create a stable string representation of telemetry tags."""

    tags = parse_tags(value)

    return json.dumps(
        tags,
        sort_keys=True,
        default=str
    )


def check_telemetry_quality(df: pd.DataFrame) -> None:
    """Display basic telemetry data-quality information."""

    print("\n========== TELEMETRY DATA QUALITY ==========")

    print("\nTotal records:", len(df))

    if "entity_id" in df.columns:
        print("Unique entities:", df["entity_id"].nunique())

    print("\nMissing values:")
    print(df.isnull().sum())

    required_columns = [
        "timestamp",
        "source_type",
        "entity_id",
        "metric_name",
        "metric_value"
    ]

    missing_columns = [
        col for col in required_columns
        if col not in df.columns
    ]

    if missing_columns:
        print("\nMissing required columns:", missing_columns)
        print("\n============================================")
        return

    duplicate_check = df.copy()

    if "tags" not in duplicate_check.columns:
        duplicate_check["tags"] = "{}"

    duplicate_check["tags"] = (
        duplicate_check["tags"].apply(normalize_tags)
    )

    duplicate_columns = [
        "timestamp",
        "source_type",
        "entity_id",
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
    Convert long-format telemetry into wide-format features.

    Features:
    - Preserve source-aware resource identity.
    - Aggregate interface-level network metrics.
    - Preserve individual disk/mountpoint measurements.
    - Calculate rolling statistics independently per resource.
    - Prevent rolling calculations across collection sessions.
    """

    # 1. Validate parameters.
    if (
        not isinstance(window, int)
        or isinstance(window, bool)
        or window < 1
    ):
        raise ValueError("window must be a positive integer.")

    if (
        not isinstance(max_gap_seconds, (int, float))
        or isinstance(max_gap_seconds, bool)
        or max_gap_seconds <= 0
    ):
        raise ValueError("max_gap_seconds must be positive.")

    # 2. Validate required columns.
    required_columns = [
        "timestamp",
        "entity_id",
        "source_type",
        "metric_name",
        "metric_value"
    ]

    missing_columns = [
        col for col in required_columns
        if col not in df.columns
    ]

    if missing_columns:
        raise ValueError(f"Missing columns: {missing_columns}")

    if df.empty:
        raise ValueError("Telemetry DataFrame is empty.")

    # 3. Work on a copy.
    data = df.copy()

    if "hostname" not in data.columns:
        data["hostname"] = None

    if "tags" not in data.columns:
        data["tags"] = "{}"

    # 4. Normalize data types.
    data["timestamp"] = pd.to_datetime(
        data["timestamp"],
        utc=True,
        errors="raise"
    )

    data["metric_value"] = pd.to_numeric(
        data["metric_value"],
        errors="raise"
    )

    if data["metric_value"].isna().any():
        raise ValueError("Missing metric values found.")

    if not np.isfinite(data["metric_value"].to_numpy()).all():
        raise ValueError("Non-finite metric values found.")

    for column in [
        "source_type",
        "entity_id",
        "metric_name"
    ]:
        if data[column].isna().any():
            raise ValueError(
                f"Missing values found in required column: {column}"
            )

        if data[column].astype(str).str.strip().eq("").any():
            raise ValueError(
                f"Empty values found in required column: {column}"
            )

    # 5. Normalize optional hostname metadata.
    data["hostname"] = data["hostname"].replace(
        r"^\s*$",
        pd.NA,
        regex=True
    )

    data["hostname"] = (
        data.groupby(
            ["source_type", "entity_id"],
            dropna=False
        )["hostname"]
        .transform("first")
    )

    # 6. Normalize tags and check duplicate observations.
    data["_normalized_tags"] = (
        data["tags"].apply(normalize_tags)
    )

    duplicate_rows = data.duplicated(
        [
            "timestamp",
            "source_type",
            "entity_id",
            "metric_name",
            "_normalized_tags"
        ]
    )

    if duplicate_rows.any():
        raise ValueError(
            "Duplicate telemetry observations found."
        )

    # 7. Preserve individual disk/mountpoint identity.
    disk_mask = data["metric_name"].eq("disk_usage")

    for index in data.index[disk_mask]:

        tags = parse_tags(data.at[index, "tags"])

        mountpoint = tags.get("mountpoint")

        if mountpoint is None or not str(mountpoint).strip():
            mountpoint = "unknown"

        # The mountpoint becomes part of the feature name.
        data.at[index, "metric_name"] = (
            f"disk_usage[{mountpoint}]"
        )

    # 8. Separate network and non-network metrics.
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

    # 9. Aggregate network metrics across interfaces.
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

    # 10. Combine data for pivoting.
    data_for_pivot = pd.concat(
        [
            server_data,
            network_data
        ],
        ignore_index=True
    )

    # 11. Check for remaining pivot collisions.
    pivot_keys = [
        "timestamp",
        "entity_id",
        "source_type",
        "hostname",
        "metric_name"
    ]

    if data_for_pivot.duplicated(pivot_keys).any():
        raise ValueError(
            "Multiple observations map to the same feature. "
            "Check component tags and metric identity."
        )

    # 12. Convert long format into wide format.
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

    # 13. Define resource identity.
    resource_identity = [
        "source_type",
        "entity_id"
    ]

    wide = wide.sort_values(
        resource_identity + ["timestamp"]
    ).reset_index(drop=True)

    # 14. Identify collection sessions.
    time_gaps = (
        wide.groupby(
            resource_identity,
            dropna=False
        )["timestamp"]
        .diff()
        .dt.total_seconds()
    )

    session_groups = wide.groupby(
        resource_identity,
        sort=False,
        dropna=False
    ).ngroup()

    wide["session_id"] = (
        time_gaps.gt(max_gap_seconds)
        .groupby(session_groups)
        .cumsum()
        .astype(int)
    )

    # 15. Select rolling-feature metrics.
    rolling_metrics = [
        "cpu_usage",
        "memory_usage",
        "network_upload_bytes_per_sec",
        "network_download_bytes_per_sec"
    ]

    # Include every individual disk feature.
    disk_features = [
        column for column in wide.columns
        if column.startswith("disk_usage[")
    ]

    rolling_metrics.extend(disk_features)

    # 16. Calculate rolling mean and maximum.
    for metric in rolling_metrics:

        if metric in wide.columns:

            groups = wide.groupby(
                resource_identity + ["session_id"],
                sort=False,
                dropna=False
            )

            wide[f"{metric}_rolling_mean"] = (
                groups[metric].transform(
                    lambda series: series.rolling(
                        window=window,
                        min_periods=1
                    ).mean()
                )
            )

            wide[f"{metric}_rolling_max"] = (
                groups[metric].transform(
                    lambda series: series.rolling(
                        window=window,
                        min_periods=1
                    ).max()
                )
            )

    # 17. Calculate rolling volatility.
    for metric in [
        "cpu_usage",
        "memory_usage"
    ] + disk_features:

        if metric in wide.columns:

            groups = wide.groupby(
                resource_identity + ["session_id"],
                sort=False,
                dropna=False
            )

            wide[f"{metric}_rolling_std"] = (
                groups[metric].transform(
                    lambda series: series.rolling(
                        window=window,
                        min_periods=2
                    ).std()
                )
            )

    # 18. Calculate changes between observations.
    for metric in [
        "cpu_usage",
        "memory_usage"
    ] + disk_features:

        if metric in wide.columns:

            groups = wide.groupby(
                resource_identity + ["session_id"],
                sort=False,
                dropna=False
            )

            wide[f"{metric}_change"] = (
                groups[metric].diff()
            )

    # 19. CPU spike indicator.
    if "cpu_usage" in wide.columns:

        wide["cpu_spike"] = (
            wide["cpu_usage"] >= 80
        ).astype(int)

    # 20. Memory growth indicator.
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
