
import pandas as pd
import pytest

from src.telemetry.feature_engineering import (
    create_telemetry_features,
    check_telemetry_quality
)


def create_sample_telemetry():
    """Create realistic telemetry with two network interfaces."""

    records = []

    timestamps = pd.date_range(
        start="2026-12-27 10:00:00",
        periods=3,
        freq="5s",
        tz="UTC"
    )

    for i, timestamp in enumerate(timestamps):

        # Server-level metrics
        server_metrics = {
            "cpu_usage": 20 + (i * 10),
            "memory_usage": 40 + (i * 5),
            "disk_usage": 60
        }

        for metric_name, metric_value in server_metrics.items():
            records.append({
                "timestamp": timestamp,
                "entity_id": "test-server",
                "source_type": "server",
                "metric_name": metric_name,
                "metric_value": metric_value,
                "unit": "percent",
                "hostname": "test-host",
                "tags": "{}"
            })

        # Two independent network interfaces
        interfaces = {
            "Wi-Fi": {
                "network_bytes_sent": 1000 + (i * 100),
                "network_bytes_received": 2000 + (i * 200),
                "network_upload_bytes_per_sec": 10 + (i * 10),
                "network_download_bytes_per_sec": 20 + (i * 20)
            },
            "Ethernet": {
                "network_bytes_sent": 3000 + (i * 300),
                "network_bytes_received": 4000 + (i * 400),
                "network_upload_bytes_per_sec": 30 + (i * 30),
                "network_download_bytes_per_sec": 40 + (i * 40)
            }
        }

        for interface, metrics in interfaces.items():

            for metric_name, metric_value in metrics.items():
                records.append({
                    "timestamp": timestamp,
                    "entity_id": "test-server",
                    "source_type": "server",
                    "metric_name": metric_name,
                    "metric_value": metric_value,
                    "unit": "bytes",
                    "hostname": "test-host",
                    "tags": str({"interface": interface})
                })

    return pd.DataFrame(records)


def test_interface_metrics_are_aggregated():
    """Network metrics from interfaces should be summed."""

    df = create_sample_telemetry()

    features = create_telemetry_features(df)

    first_row = features.iloc[0]

    assert first_row["network_bytes_sent"] == 4000
    assert first_row["network_bytes_received"] == 6000

    assert first_row["network_upload_bytes_per_sec"] == 40
    assert first_row["network_download_bytes_per_sec"] == 60


def test_feature_engineering_creates_one_row_per_timestamp():
    """Multiple interface records should produce one server row."""

    df = create_sample_telemetry()

    features = create_telemetry_features(df)

    assert len(features) == 3
    assert features["timestamp"].nunique() == 3
    assert features["entity_id"].nunique() == 1


def test_exact_duplicate_observations_are_rejected():
    """Identical observations for the same interface are invalid."""

    df = create_sample_telemetry()

    duplicate = df.iloc[[0]].copy()

    df = pd.concat(
        [df, duplicate],
        ignore_index=True
    )

    with pytest.raises(
        ValueError,
        match="Duplicate telemetry observations found"
    ):
        create_telemetry_features(df)


def test_distinct_interfaces_are_not_treated_as_duplicates():
    """Different interface tags make observations distinct."""

    df = create_sample_telemetry()

    features = create_telemetry_features(df)

    assert len(features) == 3


def test_rolling_features_are_calculated_correctly():
    """Rolling means should use the configured window."""

    df = create_sample_telemetry()

    features = create_telemetry_features(
        df,
        window=2
    )

    assert features.loc[0, "cpu_usage_rolling_mean"] == 20
    assert features.loc[1, "cpu_usage_rolling_mean"] == 25
    assert features.loc[2, "cpu_usage_rolling_mean"] == 35


def test_session_boundaries_prevent_cross_session_changes():
    """Changes should not be calculated across long collection gaps."""

    df = create_sample_telemetry()

    # Move the third observation into a separate session.
    third_timestamp = (
        pd.Timestamp("2026-12-27 10:05:00", tz="UTC")
    )

    df.loc[
        df["timestamp"] == df["timestamp"].max(),
        "timestamp"
    ] = third_timestamp

    features = create_telemetry_features(
        df,
        max_gap_seconds=30
    )

    assert features["session_id"].nunique() == 2

    # First observation of the new session has no previous value.
    assert pd.isna(features.iloc[2]["cpu_usage_change"])
    assert pd.isna(features.iloc[2]["memory_usage_change"])


def test_missing_network_throughput_is_preserved():
    """Missing throughput must not be replaced with zero."""

    df = create_sample_telemetry()

    df = df[
        ~(
            (df["timestamp"] == df["timestamp"].min())
            & (
                df["metric_name"]
                == "network_upload_bytes_per_sec"
            )
        )
    ].copy()

    features = create_telemetry_features(df)

    assert pd.isna(
        features.iloc[0]["network_upload_bytes_per_sec"]
    )


def test_cpu_spike_indicator():
    """CPU spike should activate at 80 percent or higher."""

    df = create_sample_telemetry()

    df.loc[
        df["metric_name"] == "cpu_usage",
        "metric_value"
    ] = [75, 80, 90]

    features = create_telemetry_features(df)

    assert features["cpu_spike"].tolist() == [0, 1, 1]

def test_rolling_features_are_separated_by_source_type():
    """Different sources sharing an entity ID must have independent histories."""

    df = create_sample_telemetry()

    # Keep only CPU observations.
    df = df[df["metric_name"] == "cpu_usage"].copy()

    # Change the existing records into two separate sources
    # that deliberately share the same entity ID.
    container_records = df.copy()

    container_records["source_type"] = "container"
    container_records["metric_value"] = [90, 80, 70]

    df = pd.concat(
        [df, container_records],
        ignore_index=True
    )

    features = create_telemetry_features(
        df,
        window=2
    )

    server = features[
        features["source_type"] == "server"
    ].sort_values("timestamp")

    container = features[
        features["source_type"] == "container"
    ].sort_values("timestamp")

    assert server["cpu_usage_rolling_mean"].tolist() == [20, 25, 35]

    assert container["cpu_usage_rolling_mean"].tolist() == [90, 85, 75]


def test_missing_hostname_does_not_split_resource_history():
    """Missing hostname must not split one resource's time-series history."""

    df = create_sample_telemetry()

    # Remove hostname from some observations.
    df.loc[df.index[:3], "hostname"] = None

    features = create_telemetry_features(
        df,
        window=2
    )

    assert len(features) == 3
    assert features["entity_id"].nunique() == 1

    assert features["cpu_usage_rolling_mean"].tolist() == [
        20,
        25,
        35
    ]


def test_hostname_column_is_optional():
    """Feature engineering should work without a hostname column."""

    df = create_sample_telemetry().drop(
        columns=["hostname"]
    )

    features = create_telemetry_features(df)

    assert len(features) == 3
    assert features["entity_id"].nunique() == 1
    assert features["hostname"].isna().all()


def test_multiple_disk_mountpoints_are_preserved():
    """Different mountpoints must produce separate disk features."""

    df = pd.DataFrame([
        {
            "timestamp": "2026-12-27 10:00:00+00:00",
            "entity_id": "test-server",
            "source_type": "server",
            "metric_name": "disk_usage",
            "metric_value": 90.0,
            "unit": "percent",
            "hostname": "test-host",
            "tags": {"mountpoint": "C:\\"}
        },
        {
            "timestamp": "2026-12-27 10:00:00+00:00",
            "entity_id": "test-server",
            "source_type": "server",
            "metric_name": "disk_usage",
            "metric_value": 75.0,
            "unit": "percent",
            "hostname": "test-host",
            "tags": {"mountpoint": "D:\\"}
        }
    ])

    features = create_telemetry_features(df)

    assert len(features) == 1
    assert features.loc[0, r"disk_usage[C:\]"] == 90.0
    assert features.loc[0, r"disk_usage[D:\]"] == 75.0


def test_disk_rolling_features_are_calculated_independently():
    """Each disk must have its own rolling history."""

    df = pd.DataFrame([
        {
            "timestamp": timestamp,
            "entity_id": "test-server",
            "source_type": "server",
            "metric_name": "disk_usage",
            "metric_value": value,
            "unit": "percent",
            "hostname": "test-host",
            "tags": {"mountpoint": mountpoint}
        }
        for timestamp, c_value, d_value in [
            ("2026-12-27 10:00:00+00:00", 80, 50),
            ("2026-12-27 10:00:05+00:00", 90, 60),
            ("2026-12-27 10:00:10+00:00", 100, 70)
        ]
        for mountpoint, value in [
            ("C:\\", c_value),
            ("D:\\", d_value)
        ]
    ])

    features = create_telemetry_features(
        df,
        window=2
    )

    assert features[r"disk_usage[C:\]_rolling_mean"].tolist() == [
        80.0, 85.0, 95.0
    ]

    assert features[r"disk_usage[D:\]_rolling_mean"].tolist() == [
        50.0, 55.0, 65.0
    ]


def test_disk_without_mountpoint_uses_unknown_feature():
    """Disk observations without mountpoint metadata remain available."""

    df = pd.DataFrame([
        {
            "timestamp": "2026-12-27 10:00:00+00:00",
            "entity_id": "test-server",
            "source_type": "server",
            "metric_name": "disk_usage",
            "metric_value": 80.0,
            "unit": "percent",
            "hostname": "test-host",
            "tags": {}
        }
    ])

    features = create_telemetry_features(df)

    assert features.loc[0, "disk_usage[unknown]"] == 80.0
