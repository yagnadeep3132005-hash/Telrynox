
from types import SimpleNamespace
import pytest
from src.telemetry import linux_collector


def configure_linux_collector_mocks(
    monkeypatch,
    network_snapshots,
    times
):
    """Replace real Linux machine measurements with test data."""

    monkeypatch.setattr(
        linux_collector,
        "previous_network",
        {}
    )

    monkeypatch.setattr(
        linux_collector.socket,
        "gethostname",
        lambda: "test-linux-server"
    )

    monkeypatch.setattr(
        linux_collector.psutil,
        "cpu_percent",
        lambda interval: 25.0
    )

    monkeypatch.setattr(
        linux_collector.psutil,
        "virtual_memory",
        lambda: SimpleNamespace(percent=60.0)
    )

    monkeypatch.setattr(linux_collector.psutil, "disk_partitions", lambda: [
        SimpleNamespace(
            mountpoint="/",
            fstype="ext4",
            opts="rw,relatime"
        ),
        SimpleNamespace(
            mountpoint="/home",
            fstype="ext4",
            opts="rw,relatime"
        ),
    ])

    disk_values = {
        "/": 45.0,
        "/home": 70.0,
    }

    monkeypatch.setattr(
        linux_collector.psutil,
        "disk_usage",
        lambda path: SimpleNamespace(
            percent=disk_values[path]
        )
    )

    monkeypatch.setattr(
        linux_collector.psutil,
        "net_io_counters",
        lambda pernic: network_snapshots.pop(0)
    )

    monkeypatch.setattr(
        linux_collector.time,
        "monotonic",
        lambda: times.pop(0)
    )


def test_linux_cpu_and_memory_are_collected(monkeypatch):

    configure_linux_collector_mocks(
        monkeypatch,
        [{}],
        [100.0]
    )

    records = linux_collector.collect_linux_telemetry()

    cpu = next(
        record for record in records
        if record.metric_name == "cpu_usage"
    )

    memory = next(
        record for record in records
        if record.metric_name == "memory_usage"
    )

    assert cpu.metric_value == 25.0
    assert memory.metric_value == 60.0

    assert cpu.hostname == "test-linux-server"
    assert memory.hostname == "test-linux-server"


def test_linux_multiple_disk_mountpoints_are_collected(
    monkeypatch
):

    configure_linux_collector_mocks(
        monkeypatch,
        [{}],
        [100.0]
    )

    records = linux_collector.collect_linux_telemetry()

    disk_records = [
        record for record in records
        if record.metric_name == "disk_usage"
    ]

    disk_values = {
        record.tags["mountpoint"]: record.metric_value
        for record in disk_records
    }

    assert disk_values == {
        "/": 45.0,
        "/home": 70.0,
    }


def test_linux_inaccessible_disk_does_not_stop_collection(
    monkeypatch
):

    configure_linux_collector_mocks(
        monkeypatch,
        [{}],
        [100.0]
    )

    def mock_disk_usage(path):

        if path == "/home":
            raise PermissionError("Access denied")

        return SimpleNamespace(percent=45.0)

    monkeypatch.setattr(
        linux_collector.psutil,
        "disk_usage",
        mock_disk_usage
    )

    records = linux_collector.collect_linux_telemetry()

    disk_records = [
        record for record in records
        if record.metric_name == "disk_usage"
    ]

    assert len(disk_records) == 1
    assert disk_records[0].tags["mountpoint"] == "/"


def test_linux_network_interfaces_are_collected_independently(
    monkeypatch
):

    network_snapshots = [
        {
            "eth0": SimpleNamespace(
                bytes_sent=1000,
                bytes_recv=2000
            ),
            "lo": SimpleNamespace(
                bytes_sent=3000,
                bytes_recv=4000
            )
        }
    ]

    configure_linux_collector_mocks(
        monkeypatch,
        network_snapshots,
        [100.0]
    )

    records = linux_collector.collect_linux_telemetry()

    network_records = [
        record for record in records
        if record.metric_name.startswith("network_")
    ]

    assert len(network_records) == 4

    interfaces = {
        record.tags["interface"]
        for record in network_records
    }

    assert interfaces == {"eth0", "lo"}


def test_linux_network_throughput_is_calculated(
    monkeypatch
):

    network_snapshots = [
        {
            "eth0": SimpleNamespace(
                bytes_sent=1000,
                bytes_recv=2000
            )
        },
        {
            "eth0": SimpleNamespace(
                bytes_sent=1500,
                bytes_recv=3000
            )
        }
    ]

    configure_linux_collector_mocks(
        monkeypatch,
        network_snapshots,
        [100.0, 105.0]
    )

    linux_collector.collect_linux_telemetry()

    records = linux_collector.collect_linux_telemetry()

    upload = next(
        record for record in records
        if record.metric_name == "network_upload_bytes_per_sec"
    )

    download = next(
        record for record in records
        if record.metric_name == "network_download_bytes_per_sec"
    )

    assert upload.metric_value == 100.0
    assert download.metric_value == 200.0

def test_linux_network_counter_reset_does_not_create_negative_throughput(
    monkeypatch
):
    network_snapshots = [
        {
            "eth0": SimpleNamespace(
                bytes_sent=5000,
                bytes_recv=8000
            )
        },
        {
            "eth0": SimpleNamespace(
                bytes_sent=100,
                bytes_recv=200
            )
        }
    ]

    configure_linux_collector_mocks(
        monkeypatch,
        network_snapshots,
        [100.0, 105.0]
    )

    # First observation establishes the baseline.
    linux_collector.collect_linux_telemetry()

    # Second observation has lower counters.
    records = linux_collector.collect_linux_telemetry()

    throughput_records = [
        record for record in records
        if record.metric_name in (
            "network_upload_bytes_per_sec",
            "network_download_bytes_per_sec"
        )
    ]

    # Counter reset must not produce negative throughput.
    assert throughput_records == []

    # Cumulative counters must still be collected.
    network_records = [
        record for record in records
        if record.metric_name in (
            "network_bytes_sent",
            "network_bytes_received"
        )
    ]

    assert len(network_records) == 2


def test_writable_linux_filesystem_is_monitored():
    partition = SimpleNamespace(
        mountpoint="/",
        fstype="ext4",
        opts="rw,relatime"
    )

    assert linux_collector.should_monitor_partition(partition) is True


def test_read_only_filesystem_is_excluded():
    partition = SimpleNamespace(
        mountpoint="/system",
        fstype="ext4",
        opts="ro,relatime"
    )

    assert linux_collector.should_monitor_partition(partition) is False


def test_temporary_filesystem_is_excluded():
    partition = SimpleNamespace(
        mountpoint="/run",
        fstype="tmpfs",
        opts="rw,nosuid"
    )

    assert linux_collector.should_monitor_partition(partition) is False


def test_overlay_filesystem_is_excluded():
    partition = SimpleNamespace(
        mountpoint="/overlay",
        fstype="overlay",
        opts="rw,relatime"
    )

    assert linux_collector.should_monitor_partition(partition) is False


def test_iso_filesystem_is_excluded():
    partition = SimpleNamespace(
        mountpoint="/mnt/docker",
        fstype="iso9660",
        opts="ro,relatime"
    )

    assert linux_collector.should_monitor_partition(partition) is False


def test_windows_9p_mount_is_excluded():
    partition = SimpleNamespace(
        mountpoint="/mnt/c",
        fstype="9p",
        opts="rw,relatime"
    )

    assert linux_collector.should_monitor_partition(partition) is False


def test_linux_zero_elapsed_time_does_not_create_throughput(
    monkeypatch
):
    network_snapshots = [
        {
            "eth0": SimpleNamespace(
                bytes_sent=1000,
                bytes_recv=2000
            )
        },
        {
            "eth0": SimpleNamespace(
                bytes_sent=1500,
                bytes_recv=3000
            )
        }
    ]

    configure_linux_collector_mocks(
        monkeypatch,
        network_snapshots,
        [100.0, 100.0]
    )

    # First observation establishes the baseline.
    linux_collector.collect_linux_telemetry()

    # Second observation occurs at the same monotonic time.
    records = linux_collector.collect_linux_telemetry()

    throughput_records = [
        record for record in records
        if record.metric_name in (
            "network_upload_bytes_per_sec",
            "network_download_bytes_per_sec"
        )
    ]

    assert throughput_records == []

    # Cumulative network counters must still be collected.
    cumulative_records = [
        record for record in records
        if record.metric_name in (
            "network_bytes_sent",
            "network_bytes_received"
        )
    ]

    assert len(cumulative_records) == 2


def test_linux_disappeared_interface_does_not_create_stale_throughput(
    monkeypatch
):
    network_snapshots = [
        {
            "eth0": SimpleNamespace(
                bytes_sent=1000,
                bytes_recv=2000
            )
        },
        {},
        {
            "eth0": SimpleNamespace(
                bytes_sent=500,
                bytes_recv=700
            )
        }
    ]

    configure_linux_collector_mocks(
        monkeypatch,
        network_snapshots,
        [100.0, 105.0, 110.0]
    )

    # First observation establishes the eth0 baseline.
    linux_collector.collect_linux_telemetry()

    # Second observation: eth0 disappears.
    linux_collector.collect_linux_telemetry()

    # Third observation: eth0 returns with new counters.
    records = linux_collector.collect_linux_telemetry()

    throughput_records = [
        record for record in records
        if record.metric_name in (
            "network_upload_bytes_per_sec",
            "network_download_bytes_per_sec"
        )
    ]

    # The reappearing interface must establish a new baseline.
    assert throughput_records == []

    cumulative_records = [
        record for record in records
        if record.metric_name in (
            "network_bytes_sent",
            "network_bytes_received"
        )
    ]

    assert len(cumulative_records) == 2


def test_linux_new_interface_establishes_its_own_baseline(
    monkeypatch
):
    network_snapshots = [
        {
            "eth0": SimpleNamespace(
                bytes_sent=1000,
                bytes_recv=2000
            )
        },
        {
            "eth0": SimpleNamespace(
                bytes_sent=1500,
                bytes_recv=2500
            ),
            "eth1": SimpleNamespace(
                bytes_sent=300,
                bytes_recv=600
            )
        }
    ]

    configure_linux_collector_mocks(
        monkeypatch,
        network_snapshots,
        [100.0, 105.0]
    )

    linux_collector.collect_linux_telemetry()

    records = linux_collector.collect_linux_telemetry()

    eth1_records = [
        record for record in records
        if record.tags.get("interface") == "eth1"
    ]

    assert len(eth1_records) == 2

    assert {
        record.metric_name for record in eth1_records
    } == {
        "network_bytes_sent",
        "network_bytes_received"
    }

    assert all(
        record.metric_value >= 0
        for record in eth1_records
    )


def test_linux_missing_network_counters_do_not_crash_collection(
    monkeypatch
):
    network_snapshots = [
        None
    ]

    configure_linux_collector_mocks(
        monkeypatch,
        network_snapshots,
        [100.0]
    )

    records = linux_collector.collect_linux_telemetry()

    # CPU, memory and eligible disk metrics should still be collected.
    metric_names = {
        record.metric_name for record in records
    }

    assert "cpu_usage" in metric_names
    assert "memory_usage" in metric_names
    assert "disk_usage" in metric_names

    # No network records should be generated without network data.
    assert not any(
        name.startswith("network_")
        for name in metric_names
    )


def test_linux_network_recovery_establishes_fresh_baseline(
    monkeypatch
):
    network_snapshots = [
        {
            "eth0": SimpleNamespace(
                bytes_sent=1000,
                bytes_recv=2000
            )
        },
        None,
        {
            "eth0": SimpleNamespace(
                bytes_sent=5000,
                bytes_recv=7000
            )
        }
    ]

    configure_linux_collector_mocks(
        monkeypatch,
        network_snapshots,
        [100.0, 105.0, 110.0]
    )

    # First observation establishes the original baseline.
    linux_collector.collect_linux_telemetry()

    # Second observation: network counters unavailable.
    linux_collector.collect_linux_telemetry()

    # Third observation: network returns.
    records = linux_collector.collect_linux_telemetry()

    throughput_records = [
        record for record in records
        if record.metric_name in (
            "network_upload_bytes_per_sec",
            "network_download_bytes_per_sec"
        )
    ]

    # A fresh baseline must be established first.
    assert throughput_records == []

    cumulative_records = [
        record for record in records
        if record.metric_name in (
            "network_bytes_sent",
            "network_bytes_received"
        )
    ]

    assert len(cumulative_records) == 2


def test_linux_cpu_failure_does_not_stop_other_collection(
    monkeypatch
):
    configure_linux_collector_mocks(
        monkeypatch,
        [
            {
                "eth0": SimpleNamespace(
                    bytes_sent=1000,
                    bytes_recv=2000
                )
            }
        ],
        [100.0]
    )

    def failing_cpu_collection(interval):
        raise OSError("CPU information unavailable")

    monkeypatch.setattr(
        linux_collector.psutil,
        "cpu_percent",
        failing_cpu_collection
    )

    records = linux_collector.collect_linux_telemetry()

    metric_names = {
        record.metric_name for record in records
    }

    assert "cpu_usage" not in metric_names
    assert "memory_usage" in metric_names
    assert "disk_usage" in metric_names

    assert any(
        name.startswith("network_")
        for name in metric_names
    )


def test_linux_memory_failure_does_not_stop_other_collection(
    monkeypatch
):
    configure_linux_collector_mocks(
        monkeypatch,
        [
            {
                "eth0": SimpleNamespace(
                    bytes_sent=1000,
                    bytes_recv=2000
                )
            }
        ],
        [100.0]
    )

    def failing_memory_collection():
        raise OSError("Memory information unavailable")

    monkeypatch.setattr(
        linux_collector.psutil,
        "virtual_memory",
        failing_memory_collection
    )

    records = linux_collector.collect_linux_telemetry()

    metric_names = {
        record.metric_name for record in records
    }

    assert "cpu_usage" in metric_names
    assert "memory_usage" not in metric_names
    assert "disk_usage" in metric_names

    assert any(
        name.startswith("network_")
        for name in metric_names
    )

def test_linux_disk_partition_failure_does_not_stop_other_collection(
    monkeypatch
):
    configure_linux_collector_mocks(
        monkeypatch,
        [
            {
                "eth0": SimpleNamespace(
                    bytes_sent=1000,
                    bytes_recv=2000
                )
            }
        ],
        [100.0]
    )

    def failing_disk_partitions():
        raise OSError("Disk partition information unavailable")

    monkeypatch.setattr(
        linux_collector.psutil,
        "disk_partitions",
        failing_disk_partitions
    )

    records = linux_collector.collect_linux_telemetry()

    metric_names = {
        record.metric_name for record in records
    }

    assert "cpu_usage" in metric_names
    assert "memory_usage" in metric_names
    assert "disk_usage" not in metric_names

    assert any(
        name.startswith("network_")
        for name in metric_names
    )

def test_linux_disk_recovery_after_temporary_failure(monkeypatch):
    configure_linux_collector_mocks(
        monkeypatch,
        [
            {
                "eth0": SimpleNamespace(
                    bytes_sent=1000,
                    bytes_recv=2000
                )
            },
            {
                "eth0": SimpleNamespace(
                    bytes_sent=2000,
                    bytes_recv=4000
                )
            }
        ],
        [100.0, 100.0]
    )

    disk_available = False

    def mock_disk_partitions():
        if not disk_available:
            raise OSError("Temporary disk discovery failure")

        return [
            SimpleNamespace(
                device="/dev/sda1",
                mountpoint="/",
                fstype="ext4",
                opts="rw,relatime"
            )
        ]

    monkeypatch.setattr(
        linux_collector.psutil,
        "disk_partitions",
        mock_disk_partitions
    )

    # First collection: disk discovery fails.
    first_records = linux_collector.collect_linux_telemetry()

    assert not any(
        record.metric_name == "disk_usage"
        for record in first_records
    )

    # Disk becomes available again.
    disk_available = True

    # Second collection: disk telemetry should recover.
    second_records = linux_collector.collect_linux_telemetry()

    assert any(
        record.metric_name == "disk_usage"
        for record in second_records
    )

def test_linux_invalid_network_interface_does_not_stop_other_interfaces(
    monkeypatch
):
    configure_linux_collector_mocks(
        monkeypatch,
        [
            {
                "eth0": None,
                "eth1": SimpleNamespace(
                    bytes_sent=2000,
                    bytes_recv=4000
                )
            }
        ],
        [100.0]
    )

    records = linux_collector.collect_linux_telemetry()

    metric_names = {
        record.metric_name for record in records
    }

    assert "cpu_usage" in metric_names
    assert "memory_usage" in metric_names
    assert "disk_usage" in metric_names

    assert any(
        name.startswith("network_")
        for name in metric_names
    )

def test_linux_network_interface_recovers_after_invalid_data(
    monkeypatch
):
    configure_linux_collector_mocks(
        monkeypatch,
        [
            {
                "eth0": None
            },
            {
                "eth0": SimpleNamespace(
                    bytes_sent=2000,
                    bytes_recv=4000
                )
            }
        ],
        [100.0, 100.0]
    )

    first_records = linux_collector.collect_linux_telemetry()

    assert not any(
        record.metric_name.startswith("network_")
        for record in first_records
    )

    second_records = linux_collector.collect_linux_telemetry()

    assert any(
        record.metric_name.startswith("network_")
        for record in second_records
    )

def test_linux_invalid_network_counter_does_not_stop_collection(
    monkeypatch
):
    configure_linux_collector_mocks(
        monkeypatch,
        [
            {
                "eth0": SimpleNamespace(
                    bytes_sent=None,
                    bytes_recv=2000
                ),
                "eth1": SimpleNamespace(
                    bytes_sent=3000,
                    bytes_recv=4000
                )
            }
        ],
        [100.0]
    )

    records = linux_collector.collect_linux_telemetry()

    metric_names = {
        record.metric_name for record in records
    }

    assert "cpu_usage" in metric_names
    assert "memory_usage" in metric_names
    assert "disk_usage" in metric_names

    assert any(
        name.startswith("network_")
        for name in metric_names
    )

def test_linux_network_counter_recovers_after_invalid_value(
    monkeypatch
):
    configure_linux_collector_mocks(
        monkeypatch,
        [
            {
                "eth0": SimpleNamespace(
                    bytes_sent=None,
                    bytes_recv=2000
                )
            },
            {
                "eth0": SimpleNamespace(
                    bytes_sent=3000,
                    bytes_recv=4000
                )
            }
        ],
        [100.0, 100.0]
    )

    first_records = linux_collector.collect_linux_telemetry()

    assert not any(
        record.metric_name.startswith("network_")
        for record in first_records
    )

    second_records = linux_collector.collect_linux_telemetry()

    assert any(
        record.metric_name.startswith("network_")
        for record in second_records
    )

def test_linux_non_finite_and_negative_network_counters_are_skipped(
    monkeypatch
):
    configure_linux_collector_mocks(
        monkeypatch,
        [
            {
                "eth0": SimpleNamespace(
                    bytes_sent=float("nan"),
                    bytes_recv=2000
                ),
                "eth1": SimpleNamespace(
                    bytes_sent=3000,
                    bytes_recv=float("inf")
                ),
                "eth2": SimpleNamespace(
                    bytes_sent=-100,
                    bytes_recv=4000
                ),
                "eth3": SimpleNamespace(
                    bytes_sent=5000,
                    bytes_recv=6000
                )
            }
        ],
        [100.0]
    )

    records = linux_collector.collect_linux_telemetry()

    network_records = [
        record for record in records
        if record.metric_name.startswith("network_")
    ]

    interfaces = {
        record.tags["interface"]
        for record in network_records
    }

    assert interfaces == {"eth3"}
    assert len(network_records) == 2

def test_missing_api_key_stops_collector(monkeypatch):
    monkeypatch.setattr(
        linux_collector,
        "API_KEY",
        ""
    )

    with pytest.raises(RuntimeError):
        linux_collector.run_collector()


def test_invalid_collection_interval_is_rejected(monkeypatch):
    monkeypatch.setattr(
        linux_collector,
        "API_KEY",
        "test-api-key"
    )

    with pytest.raises(ValueError):
        linux_collector.run_collector(
            collection_interval=0
        )


def test_negative_collection_interval_is_rejected(monkeypatch):
    monkeypatch.setattr(
        linux_collector,
        "API_KEY",
        "test-api-key"
    )

    with pytest.raises(ValueError):
        linux_collector.run_collector(
            collection_interval=-5
        )
