import pytest
from types import SimpleNamespace

from src.telemetry import server_collector


def configure_collector_mocks(monkeypatch, network_snapshots, times):
    """Replace real machine measurements with predictable test data."""

    monkeypatch.setattr(
        server_collector,
        "previous_network",
        {}
    )

    monkeypatch.setattr(
        server_collector.socket,
        "gethostname",
        lambda: "test-server"
    )

    monkeypatch.setattr(
        server_collector.psutil,
        "cpu_percent",
        lambda interval: 25.0
    )

    monkeypatch.setattr(
        server_collector.psutil,
        "virtual_memory",
        lambda: SimpleNamespace(percent=60.0)
    )

    monkeypatch.setattr(
        server_collector.psutil,
        "disk_partitions",
        lambda all=False: [
            SimpleNamespace(mountpoint="C:\\"),
        ]
    )

    monkeypatch.setattr(
        server_collector.psutil,
        "disk_usage",
        lambda path: SimpleNamespace(percent=70.0)
    )

    monkeypatch.setattr(
        server_collector.psutil,
        "net_io_counters",
        lambda pernic: network_snapshots.pop(0)
    )

    monkeypatch.setattr(
        server_collector.time,
        "monotonic",
        lambda: times.pop(0)
    )


def test_multiple_network_interfaces_are_collected_independently(
    monkeypatch
):
    network_snapshots = [
        {
            "Wi-Fi": SimpleNamespace(
                bytes_sent=1000,
                bytes_recv=2000
            ),
            "Ethernet": SimpleNamespace(
                bytes_sent=3000,
                bytes_recv=4000
            )
        }
    ]

    configure_collector_mocks(
        monkeypatch,
        network_snapshots,
        [100.0]
    )

    records = server_collector.collect_server_telemetry()

    network_records = [
        record for record in records
        if record.metric_name.startswith("network_")
    ]

    # Two interfaces, two cumulative metrics each.
    assert len(network_records) == 4

    interfaces = {
        record.tags["interface"]
        for record in network_records
    }

    assert interfaces == {"Wi-Fi", "Ethernet"}

    wifi_sent = next(
        record for record in network_records
        if record.metric_name == "network_bytes_sent"
        and record.tags["interface"] == "Wi-Fi"
    )

    ethernet_sent = next(
        record for record in network_records
        if record.metric_name == "network_bytes_sent"
        and record.tags["interface"] == "Ethernet"
    )

    assert wifi_sent.metric_value == 1000
    assert ethernet_sent.metric_value == 3000


def test_network_throughput_is_calculated_independently(
    monkeypatch
):
    network_snapshots = [
        {
            "Wi-Fi": SimpleNamespace(
                bytes_sent=1000,
                bytes_recv=2000
            ),
            "Ethernet": SimpleNamespace(
                bytes_sent=5000,
                bytes_recv=7000
            )
        },
        {
            "Wi-Fi": SimpleNamespace(
                bytes_sent=1500,
                bytes_recv=3000
            ),
            "Ethernet": SimpleNamespace(
                bytes_sent=6000,
                bytes_recv=9000
            )
        }
    ]

    configure_collector_mocks(
        monkeypatch,
        network_snapshots,
        [100.0, 105.0]
    )

    # First observation establishes the baseline.
    server_collector.collect_server_telemetry()

    # Second observation calculates throughput.
    records = server_collector.collect_server_telemetry()

    wifi_upload = next(
        record for record in records
        if record.metric_name == "network_upload_bytes_per_sec"
        and record.tags["interface"] == "Wi-Fi"
    )

    wifi_download = next(
        record for record in records
        if record.metric_name == "network_download_bytes_per_sec"
        and record.tags["interface"] == "Wi-Fi"
    )

    ethernet_upload = next(
        record for record in records
        if record.metric_name == "network_upload_bytes_per_sec"
        and record.tags["interface"] == "Ethernet"
    )

    ethernet_download = next(
        record for record in records
        if record.metric_name == "network_download_bytes_per_sec"
        and record.tags["interface"] == "Ethernet"
    )

    # Wi-Fi: (1500 - 1000) / 5 = 100 bytes/sec
    assert wifi_upload.metric_value == 100.0

    # Wi-Fi: (3000 - 2000) / 5 = 200 bytes/sec
    assert wifi_download.metric_value == 200.0

    # Ethernet: (6000 - 5000) / 5 = 200 bytes/sec
    assert ethernet_upload.metric_value == 200.0

    # Ethernet: (9000 - 7000) / 5 = 400 bytes/sec
    assert ethernet_download.metric_value == 400.0


def test_new_network_interface_establishes_baseline(
    monkeypatch
):
    network_snapshots = [
        {
            "Wi-Fi": SimpleNamespace(
                bytes_sent=1000,
                bytes_recv=2000
            )
        },
        {
            "Wi-Fi": SimpleNamespace(
                bytes_sent=1500,
                bytes_recv=3000
            ),
            "Ethernet": SimpleNamespace(
                bytes_sent=5000,
                bytes_recv=7000
            )
        }
    ]

    configure_collector_mocks(
        monkeypatch,
        network_snapshots,
        [100.0, 105.0]
    )

    # First observation: only Wi-Fi exists.
    server_collector.collect_server_telemetry()

    # Second observation: Ethernet appears.
    records = server_collector.collect_server_telemetry()

    ethernet_throughput = [
        record for record in records
        if record.metric_name in (
            "network_upload_bytes_per_sec",
            "network_download_bytes_per_sec"
        )
        and record.tags["interface"] == "Ethernet"
    ]

    # No throughput should be generated for a new interface
    # until a second counter observation is available.
    assert ethernet_throughput == []

    # Cumulative counters should still be collected.
    ethernet_counters = [
        record for record in records
        if record.metric_name in (
            "network_bytes_sent",
            "network_bytes_received"
        )
        and record.tags["interface"] == "Ethernet"
    ]

    assert len(ethernet_counters) == 2


def test_multiple_disk_partitions_are_collected_independently(
    monkeypatch
):
    configure_collector_mocks(
        monkeypatch,
        [
            {
                "Wi-Fi": SimpleNamespace(
                    bytes_sent=1000,
                    bytes_recv=2000
                )
            }
        ],
        [100.0]
    )

    partitions = [
        SimpleNamespace(mountpoint="C:\\"),
        SimpleNamespace(mountpoint="D:\\"),
        SimpleNamespace(mountpoint="E:\\")
    ]

    monkeypatch.setattr(
        server_collector.psutil,
        "disk_partitions",
        lambda all=False: partitions
    )

    disk_values = {
        "C:\\": 65.0,
        "D:\\": 42.0,
        "E:\\": 78.0
    }

    monkeypatch.setattr(
        server_collector.psutil,
        "disk_usage",
        lambda path: SimpleNamespace(
            percent=disk_values[path]
        )
    )

    records = server_collector.collect_server_telemetry()

    disk_records = [
        record for record in records
        if record.metric_name == "disk_usage"
    ]

    assert len(disk_records) == 3

    disk_usage_by_drive = {
        record.tags["mountpoint"]: record.metric_value
        for record in disk_records
    }

    assert disk_usage_by_drive == {
        "C:\\": 65.0,
        "D:\\": 42.0,
        "E:\\": 78.0
    }


def test_inaccessible_disk_partition_does_not_stop_collection(
    monkeypatch
):
    configure_collector_mocks(
        monkeypatch,
        [
            {
                "Wi-Fi": SimpleNamespace(
                    bytes_sent=1000,
                    bytes_recv=2000
                )
            }
        ],
        [100.0]
    )

    partitions = [
        SimpleNamespace(mountpoint="C:\\"),
        SimpleNamespace(mountpoint="D:\\"),
        SimpleNamespace(mountpoint="E:\\")
    ]

    monkeypatch.setattr(
        server_collector.psutil,
        "disk_partitions",
        lambda all=False: partitions
    )

    disk_values = {
        "C:\\": 65.0,
        "E:\\": 78.0
    }

    def mock_disk_usage(path):

        if path == "D:\\":
            raise PermissionError("Access denied")

        return SimpleNamespace(
            percent=disk_values[path]
        )

    monkeypatch.setattr(
        server_collector.psutil,
        "disk_usage",
        mock_disk_usage
    )

    records = server_collector.collect_server_telemetry()

    disk_records = [
        record for record in records
        if record.metric_name == "disk_usage"
    ]

    assert len(disk_records) == 2

    collected_mountpoints = {
        record.tags["mountpoint"]
        for record in disk_records
    }

    assert collected_mountpoints == {
        "C:\\",
        "E:\\"
    }

def test_zero_collection_interval_is_rejected(monkeypatch):

    def stop_collector():
        raise RuntimeError("Collector reached collection loop")

    monkeypatch.setattr(
        server_collector,
        "transmit_pending_batches",
        lambda: None
    )

    monkeypatch.setattr(
        server_collector,
        "collect_server_telemetry",
        stop_collector
    )

    with pytest.raises(ValueError):
        server_collector.run_collector(collection_interval=0)


def test_negative_collection_interval_is_rejected(monkeypatch):

    def stop_collector():
        raise RuntimeError("Collector reached collection loop")

    monkeypatch.setattr(
        server_collector,
        "transmit_pending_batches",
        lambda: None
    )

    monkeypatch.setattr(
        server_collector,
        "collect_server_telemetry",
        stop_collector
    )

    with pytest.raises(ValueError):
        server_collector.run_collector(collection_interval=-5)
