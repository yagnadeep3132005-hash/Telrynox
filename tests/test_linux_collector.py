
from types import SimpleNamespace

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