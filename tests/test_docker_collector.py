import pytest
from types import SimpleNamespace
from datetime import datetime, timezone
from src.telemetry import docker_collector

TEST_TIMESTAMP = datetime(
    2026, 12, 30, 12, 0, 0,
    tzinfo=timezone.utc
)

def create_mock_container():
    """Create a predictable Docker container for testing."""

    return SimpleNamespace(
        id="test-container-001",
        name="test-container",
        image=SimpleNamespace(
            tags=["test-image:latest"]
        )
    )


def test_cpu_metrics_are_calculated_correctly():
    container = create_mock_container()

    stats = {
        "cpu_stats": {
            "cpu_usage": {
                "total_usage": 150,
                "percpu_usage": [1, 2, 3, 4]
            },
            "system_cpu_usage": 2000,
            "online_cpus": 4
        },
        "precpu_stats": {
            "cpu_usage": {
                "total_usage": 100
            },
            "system_cpu_usage": 1000
        }
    }

    records = docker_collector.collect_cpu_metrics(
        stats,
        TEST_TIMESTAMP,
        container,
        "test-host",
        "running"
    )

    cpu = next(
        record for record in records
        if record.metric_name == "container_cpu_usage"
    )

    # (50 / 1000) * 4 * 100 = 20%
    assert cpu.metric_value == 20.0
    assert cpu.unit == "percent"
    assert cpu.source_type == "container"


def test_memory_metrics_are_calculated_correctly():
    container = create_mock_container()

    stats = {
        "memory_stats": {
            "usage": 500,
            "limit": 2000
        }
    }

    records = docker_collector.collect_memory_metrics(
        stats,
        TEST_TIMESTAMP,
        container,
        "test-host",
        "running"
    )

    metrics = {
        record.metric_name: record.metric_value
        for record in records
    }

    assert metrics["container_memory_usage"] == 500
    assert metrics["container_memory_limit"] == 2000
    assert metrics["container_memory_usage_percent"] == 25.0


def test_network_metrics_are_calculated_correctly(monkeypatch):
    container = create_mock_container()

    # Start with a clean network measurement state.
    monkeypatch.setattr(
        docker_collector,
        "previous_network",
        {}
    )

    times = iter([100.0, 105.0])

    monkeypatch.setattr(
        docker_collector.time,
        "monotonic",
        lambda: next(times)
    )

    first_stats = {
        "networks": {
            "eth0": {
                "rx_bytes": 1000,
                "tx_bytes": 2000
            }
        }
    }

    second_stats = {
        "networks": {
            "eth0": {
                "rx_bytes": 2000,
                "tx_bytes": 3000
            }
        }
    }

    # First observation establishes the baseline.
    docker_collector.collect_network_metrics(
        first_stats,
        TEST_TIMESTAMP,
        container,
        "test-host",
        "running"
    )

    # Second observation calculates throughput.
    records = docker_collector.collect_network_metrics(
        second_stats,
        TEST_TIMESTAMP,
        container,
        "test-host",
        "running"
    )

    metrics = {
        record.metric_name: record.metric_value
        for record in records
    }

    assert metrics["container_network_bytes_received"] == 2000
    assert metrics["container_network_bytes_sent"] == 3000

    # (2000 - 1000) / 5 = 200 bytes/sec
    assert metrics["container_network_receive_bytes_per_sec"] == 200.0

    # (3000 - 2000) / 5 = 200 bytes/sec
    assert metrics["container_network_transmit_bytes_per_sec"] == 200.0


def test_disk_metrics_are_calculated_correctly():
    container = create_mock_container()

    stats = {
        "blkio_stats": {
            "io_service_bytes_recursive": [
                {"op": "Read", "value": 5000},
                {"op": "Write", "value": 3000},
                {"op": "Read", "value": 2000},
                {"op": "Write", "value": 1000}
            ]
        }
    }

    records = docker_collector.collect_disk_metrics(
        stats,
        TEST_TIMESTAMP,
        container,
        "test-host",
        "running"
    )

    metrics = {
        record.metric_name: record.metric_value
        for record in records
    }

    assert metrics["container_disk_read_bytes"] == 7000
    assert metrics["container_disk_write_bytes"] == 4000


def test_container_discovery_and_lifecycle_metrics(monkeypatch):
    running_container = create_mock_container()
    running_container.status = "running"
    running_container.attrs = {"RestartCount": 2}
    running_container.reload = lambda: None

    running_stats = {
        "cpu_stats": {
            "cpu_usage": {
                "total_usage": 150,
                "percpu_usage": [1, 2, 3, 4]
            },
            "system_cpu_usage": 2000,
            "online_cpus": 4
        },
        "precpu_stats": {
            "cpu_usage": {"total_usage": 100},
            "system_cpu_usage": 1000
        },
        "memory_stats": {
            "usage": 500,
            "limit": 2000
        },
        "networks": {
            "eth0": {
                "rx_bytes": 1000,
                "tx_bytes": 2000
            }
        },
        "blkio_stats": {
            "io_service_bytes_recursive": [
                {"op": "Read", "value": 5000},
                {"op": "Write", "value": 3000}
            ]
        }
    }

    running_container.stats = lambda stream=False: running_stats

    stopped_container = SimpleNamespace(
        id="test-container-002",
        name="stopped-container",
        image=SimpleNamespace(tags=["stopped-image:latest"]),
        status="exited",
        attrs={"RestartCount": 1},
        reload=lambda: None
    )

    def unexpected_stats_call(stream=False):
        raise AssertionError(
            "Statistics should not be collected for stopped containers."
        )

    stopped_container.stats = unexpected_stats_call

    mock_client = SimpleNamespace(
        containers=SimpleNamespace(
            list=lambda all=True: [
                running_container,
                stopped_container
            ]
        )
    )

    monkeypatch.setattr(
        docker_collector,
        "previous_network",
        {}
    )

    monkeypatch.setattr(
        docker_collector.time,
        "monotonic",
        lambda: 100.0
    )

    monkeypatch.setattr(
        docker_collector.socket,
        "gethostname",
        lambda: "test-host"
    )

    records = docker_collector.collect_docker_telemetry(
        mock_client
    )

    # Both containers should have lifecycle metrics.
    running_records = [
        record for record in records
        if record.entity_id == running_container.id
    ]

    stopped_records = [
        record for record in records
        if record.entity_id == stopped_container.id
    ]

    assert len(running_records) == 10
    assert len(stopped_records) == 2

    # Running container lifecycle metrics.
    running_status = next(
        record for record in running_records
        if record.metric_name == "container_running"
    )

    running_restarts = next(
        record for record in running_records
        if record.metric_name == "container_restart_count"
    )

    assert running_status.metric_value == 1
    assert running_restarts.metric_value == 2

    # Stopped container lifecycle metrics.
    stopped_status = next(
        record for record in stopped_records
        if record.metric_name == "container_running"
    )

    stopped_restarts = next(
        record for record in stopped_records
        if record.metric_name == "container_restart_count"
    )

    assert stopped_status.metric_value == 0
    assert stopped_restarts.metric_value == 1

    # Stopped containers must not have live resource metrics.
    assert all(
        record.metric_name in (
            "container_running",
            "container_restart_count"
        )
        for record in stopped_records
    )


def test_one_container_failure_does_not_stop_other_containers(
    monkeypatch
):
    healthy_container = create_mock_container()
    healthy_container.status = "running"
    healthy_container.attrs = {"RestartCount": 0}
    healthy_container.reload = lambda: None

    healthy_stats = {
        "cpu_stats": {
            "cpu_usage": {
                "total_usage": 150,
                "percpu_usage": [1, 2, 3, 4]
            },
            "system_cpu_usage": 2000,
            "online_cpus": 4
        },
        "precpu_stats": {
            "cpu_usage": {"total_usage": 100},
            "system_cpu_usage": 1000
        },
        "memory_stats": {
            "usage": 500,
            "limit": 2000
        },
        "networks": {},
        "blkio_stats": {
            "io_service_bytes_recursive": []
        }
    }

    healthy_container.stats = lambda stream=False: healthy_stats

    failing_container = SimpleNamespace(
        id="failing-container-002",
        name="failing-container",
        image=SimpleNamespace(tags=["failing-image:latest"]),
        status="running",
        attrs={"RestartCount": 0},
        reload=lambda: None
    )

    def raise_docker_error(stream=False):
        raise docker_collector.docker.errors.DockerException(
            "Simulated Docker statistics failure"
        )

    failing_container.stats = raise_docker_error

    mock_client = SimpleNamespace(
        containers=SimpleNamespace(
            list=lambda all=True: [
                healthy_container,
                failing_container
            ]
        )
    )

    monkeypatch.setattr(
        docker_collector,
        "previous_network",
        {}
    )

    monkeypatch.setattr(
        docker_collector.time,
        "monotonic",
        lambda: 100.0
    )

    monkeypatch.setattr(
        docker_collector.socket,
        "gethostname",
        lambda: "test-host"
    )

    records = docker_collector.collect_docker_telemetry(
        mock_client
    )

    healthy_records = [
        record for record in records
        if record.entity_id == healthy_container.id
    ]

    failing_records = [
        record for record in records
        if record.entity_id == failing_container.id
    ]

    # Healthy container should still produce telemetry.
    assert len(healthy_records) == 10

    # Lifecycle metrics should remain available even when
    # live resource statistics cannot be collected.
    assert len(failing_records) == 2

    failing_metric_names = {
        record.metric_name
        for record in failing_records
    }

    assert failing_metric_names == {
        "container_running",
        "container_restart_count"
    }


def test_missing_memory_statistics_are_skipped():
    container = create_mock_container()

    # Missing usage and limit.
    records = docker_collector.collect_memory_metrics(
        {"memory_stats": {}},
        TEST_TIMESTAMP,
        container,
        "test-host",
        "running"
    )

    assert records == []


def test_network_counter_reset_does_not_create_negative_throughput(
    monkeypatch
):
    container = create_mock_container()

    monkeypatch.setattr(
        docker_collector,
        "previous_network",
        {}
    )

    times = iter([100.0, 105.0])

    monkeypatch.setattr(
        docker_collector.time,
        "monotonic",
        lambda: next(times)
    )

    first_stats = {
        "networks": {
            "eth0": {
                "rx_bytes": 5000,
                "tx_bytes": 8000
            }
        }
    }

    second_stats = {
        "networks": {
            "eth0": {
                "rx_bytes": 100,
                "tx_bytes": 200
            }
        }
    }

    # First observation establishes the baseline.
    docker_collector.collect_network_metrics(
        first_stats,
        TEST_TIMESTAMP,
        container,
        "test-host",
        "running"
    )

    # Second observation has lower cumulative counters.
    records = docker_collector.collect_network_metrics(
        second_stats,
        TEST_TIMESTAMP,
        container,
        "test-host",
        "running"
    )

    throughput_records = [
        record for record in records
        if record.metric_name in (
            "container_network_receive_bytes_per_sec",
            "container_network_transmit_bytes_per_sec"
        )
    ]

    # Counter reset must not produce negative throughput.
    assert throughput_records == []

    # Cumulative counters must still be collected.
    cumulative_records = [
        record for record in records
        if record.metric_name in (
            "container_network_bytes_received",
            "container_network_bytes_sent"
        )
    ]

    assert len(cumulative_records) == 2

def test_missing_api_key_stops_collector(monkeypatch):
    monkeypatch.setattr(docker_collector, "API_KEY", "")

    with pytest.raises(RuntimeError):
        docker_collector.run_collector()


def test_invalid_collection_interval_is_rejected(monkeypatch):
    monkeypatch.setattr(docker_collector, "API_KEY", "test-api-key")

    with pytest.raises(ValueError):
        docker_collector.run_collector(collection_interval=0)


def test_negative_collection_interval_is_rejected(monkeypatch):
    monkeypatch.setattr(docker_collector, "API_KEY", "test-api-key")

    with pytest.raises(ValueError):
        docker_collector.run_collector(collection_interval=-5)

def test_docker_engine_unavailable_stops_collector(monkeypatch):
    monkeypatch.setattr(docker_collector, "API_KEY", "test-api-key")

    def raise_docker_error():
        raise docker_collector.docker.errors.DockerException(
            "Docker Engine is unavailable"
        )

    monkeypatch.setattr(
        docker_collector.docker,
        "from_env",
        raise_docker_error
    )

    with pytest.raises(RuntimeError):
        docker_collector.run_collector()


def test_container_disappearing_during_reload_does_not_stop_collection(
    monkeypatch
):
    healthy_container = create_mock_container()
    healthy_container.status = "running"
    healthy_container.attrs = {"RestartCount": 0}
    healthy_container.reload = lambda: None

    healthy_container.stats = lambda stream=False: {
        "cpu_stats": {
            "cpu_usage": {"total_usage": 150},
            "system_cpu_usage": 2000,
            "online_cpus": 4
        },
        "precpu_stats": {
            "cpu_usage": {"total_usage": 100},
            "system_cpu_usage": 1000
        },
        "memory_stats": {
            "usage": 500,
            "limit": 2000
        },
        "networks": {},
        "blkio_stats": {
            "io_service_bytes_recursive": []
        }
    }

    disappeared_container = create_mock_container()
    disappeared_container.id = "disappeared-container-002"
    disappeared_container.name = "disappeared-container"

    def raise_not_found():
        raise docker_collector.docker.errors.NotFound(
            "Container no longer exists"
        )

    disappeared_container.reload = raise_not_found

    mock_client = SimpleNamespace(
        containers=SimpleNamespace(
            list=lambda all=True: [
                disappeared_container,
                healthy_container
            ]
        )
    )

    monkeypatch.setattr(
        docker_collector,
        "previous_network",
        {}
    )
    monkeypatch.setattr(
        docker_collector.time,
        "monotonic",
        lambda: 100.0
    )
    monkeypatch.setattr(
        docker_collector.socket,
        "gethostname",
        lambda: "test-host"
    )

    records = docker_collector.collect_docker_telemetry(
        mock_client
    )

    disappeared_records = [
        record for record in records
        if record.entity_id == disappeared_container.id
    ]

    healthy_records = [
        record for record in records
        if record.entity_id == healthy_container.id
    ]

    assert disappeared_records == []
    assert len(healthy_records) == 10


def test_malformed_container_statistics_do_not_stop_other_containers(
    monkeypatch
):
    healthy_container = create_mock_container()
    healthy_container.status = "running"
    healthy_container.attrs = {"RestartCount": 0}
    healthy_container.reload = lambda: None

    healthy_container.stats = lambda stream=False: {
        "cpu_stats": {
            "cpu_usage": {"total_usage": 150},
            "system_cpu_usage": 2000,
            "online_cpus": 4
        },
        "precpu_stats": {
            "cpu_usage": {"total_usage": 100},
            "system_cpu_usage": 1000
        },
        "memory_stats": {
            "usage": 500,
            "limit": 2000
        },
        "networks": {},
        "blkio_stats": {
            "io_service_bytes_recursive": []
        }
    }

    malformed_container = create_mock_container()
    malformed_container.id = "malformed-container-003"
    malformed_container.name = "malformed-container"
    malformed_container.status = "running"
    malformed_container.attrs = {"RestartCount": 0}
    malformed_container.reload = lambda: None

    # Simulate an invalid response from the Docker statistics API.
    malformed_container.stats = lambda stream=False: None

    mock_client = SimpleNamespace(
        containers=SimpleNamespace(
            list=lambda all=True: [
                malformed_container,
                healthy_container
            ]
        )
    )

    monkeypatch.setattr(
        docker_collector,
        "previous_network",
        {}
    )
    monkeypatch.setattr(
        docker_collector.time,
        "monotonic",
        lambda: 100.0
    )
    monkeypatch.setattr(
        docker_collector.socket,
        "gethostname",
        lambda: "test-host"
    )

    records = docker_collector.collect_docker_telemetry(
        mock_client
    )

    malformed_records = [
        record for record in records
        if record.entity_id == malformed_container.id
    ]

    healthy_records = [
        record for record in records
        if record.entity_id == healthy_container.id
    ]

    assert len(malformed_records) == 2
    assert len(healthy_records) == 10

@pytest.mark.parametrize(
    "memory_usage, memory_limit",
    [
        (float("nan"), 2000),
        (float("inf"), 2000),
        (float("-inf"), 2000),
        (500, float("nan")),
        (500, float("inf")),
        (500, float("-inf")),
        ("invalid", 2000),
        (500, "invalid"),
        (True, 2000),
        (500, False),
    ]
)
def test_invalid_memory_values_are_skipped(
    memory_usage,
    memory_limit
):
    container = create_mock_container()

    stats = {
        "memory_stats": {
            "usage": memory_usage,
            "limit": memory_limit
        }
    }

    records = docker_collector.collect_memory_metrics(
        stats,
        TEST_TIMESTAMP,
        container,
        "test-host",
        "running"
    )

    assert records == []

@pytest.mark.parametrize(
    "stats",
    [
        {},
        {"cpu_stats": None},
        {"cpu_stats": []},
        {"cpu_stats": {"cpu_usage": None}},
        {"cpu_stats": {"cpu_usage": []}},
        {
            "cpu_stats": {
                "cpu_usage": {"total_usage": "invalid"},
                "system_cpu_usage": 2000,
                "online_cpus": 4,
            },
            "precpu_stats": {
                "cpu_usage": {"total_usage": 100},
                "system_cpu_usage": 1000,
            },
        },
        {
            "cpu_stats": {
                "cpu_usage": {"total_usage": float("nan")},
                "system_cpu_usage": 2000,
                "online_cpus": 4,
            },
            "precpu_stats": {
                "cpu_usage": {"total_usage": 100},
                "system_cpu_usage": 1000,
            },
        },
        {
            "cpu_stats": {
                "cpu_usage": {"total_usage": 150},
                "system_cpu_usage": float("inf"),
                "online_cpus": 4,
            },
            "precpu_stats": {
                "cpu_usage": {"total_usage": 100},
                "system_cpu_usage": 1000,
            },
        },
    ],
)
def test_malformed_cpu_statistics_are_skipped(stats):
    container = create_mock_container()

    records = docker_collector.collect_cpu_metrics(
        stats,
        TEST_TIMESTAMP,
        container,
        "test-host",
        "running",
    )

    assert records == []

@pytest.mark.parametrize(
    "networks",
    [
        None,
        [],
        "invalid",
        123,
        {
            "eth0": None
        },
        {
            "eth0": []
        },
        {
            "eth0": "invalid"
        },
    ],
)
def test_malformed_network_statistics_are_skipped(
    monkeypatch,
    networks
):
    container = create_mock_container()

    monkeypatch.setattr(
        docker_collector,
        "previous_network",
        {}
    )

    monkeypatch.setattr(
        docker_collector.time,
        "monotonic",
        lambda: 100.0
    )

    stats = {
        "networks": networks
    }

    records = docker_collector.collect_network_metrics(
        stats,
        TEST_TIMESTAMP,
        container,
        "test-host",
        "running"
    )

    assert records == []

@pytest.mark.parametrize(
    "invalid_value",
    [
        -1,
        True,
        "invalid",
        12.5,
        None,
    ],
)
def test_invalid_network_counters_are_skipped(
    monkeypatch,
    invalid_value
):
    container = create_mock_container()

    monkeypatch.setattr(
        docker_collector,
        "previous_network",
        {}
    )

    monkeypatch.setattr(
        docker_collector.time,
        "monotonic",
        lambda: 100.0
    )

    stats = {
        "networks": {
            "eth0": {
                "rx_bytes": 1000,
                "tx_bytes": 2000,
            },
            "eth1": {
                "rx_bytes": invalid_value,
                "tx_bytes": 3000,
            },
        }
    }

    records = docker_collector.collect_network_metrics(
        stats,
        TEST_TIMESTAMP,
        container,
        "test-host",
        "running"
    )

    assert records == []

def test_network_throughput_recovers_after_counter_reset(
    monkeypatch
):
    container = create_mock_container()

    monkeypatch.setattr(
        docker_collector,
        "previous_network",
        {}
    )

    times = iter([100.0, 105.0, 110.0])

    monkeypatch.setattr(
        docker_collector.time,
        "monotonic",
        lambda: next(times)
    )

    def collect(received, sent):
        stats = {
            "networks": {
                "eth0": {
                    "rx_bytes": received,
                    "tx_bytes": sent,
                }
            }
        }

        return docker_collector.collect_network_metrics(
            stats,
            TEST_TIMESTAMP,
            container,
            "test-host",
            "running"
        )

    # First observation establishes the baseline.
    first_records = collect(1000, 2000)

    # Counter reset: throughput should not be calculated.
    reset_records = collect(100, 200)

    # Counters increase again: throughput should recover.
    recovered_records = collect(300, 500)

    assert len(first_records) == 2
    assert len(reset_records) == 2
    assert len(recovered_records) == 4

    metrics = {
        record.metric_name: record.metric_value
        for record in recovered_records
    }

    assert metrics[
        "container_network_receive_bytes_per_sec"
    ] == 40

    assert metrics[
        "container_network_transmit_bytes_per_sec"
    ] == 60

@pytest.mark.parametrize(
    "blkio_stats",
    [
        None,
        [],
        "invalid",
        123,
        {"io_service_bytes_recursive": None},
        {"io_service_bytes_recursive": "invalid"},
        {"io_service_bytes_recursive": 123},
        {"io_service_bytes_recursive": [None]},
        {"io_service_bytes_recursive": ["invalid"]},
        {"io_service_bytes_recursive": [123]},
    ],
)
def test_malformed_disk_statistics_are_skipped(
    blkio_stats
):
    container = create_mock_container()

    stats = {
        "blkio_stats": blkio_stats
    }

    records = docker_collector.collect_disk_metrics(
        stats,
        TEST_TIMESTAMP,
        container,
        "test-host",
        "running"
    )

    assert records == []

@pytest.mark.parametrize(
    "invalid_value",
    [
        -1,
        True,
        "invalid",
        12.5,
        None,
    ],
)
def test_invalid_disk_counters_are_skipped(
    invalid_value
):
    container = create_mock_container()

    stats = {
        "blkio_stats": {
            "io_service_bytes_recursive": [
                {"op": "Read", "value": 5000},
                {"op": "Write", "value": invalid_value},
            ]
        }
    }

    records = docker_collector.collect_disk_metrics(
        stats,
        TEST_TIMESTAMP,
        container,
        "test-host",
        "running"
    )

    assert records == []

def test_unknown_disk_operations_are_ignored():
    container = create_mock_container()

    stats = {
        "blkio_stats": {
            "io_service_bytes_recursive": [
                {"op": "Read", "value": 5000},
                {"op": "Write", "value": 3000},
                {"op": "Sync", "value": 2000},
                {"op": "Discard", "value": 1000},
            ]
        }
    }

    records = docker_collector.collect_disk_metrics(
        stats,
        TEST_TIMESTAMP,
        container,
        "test-host",
        "running"
    )

    metrics = {
        record.metric_name: record.metric_value
        for record in records
    }

    assert metrics["container_disk_read_bytes"] == 5000
    assert metrics["container_disk_write_bytes"] == 3000

def test_cpu_failure_does_not_stop_other_metric_collection(
    monkeypatch
):
    container = create_mock_container()
    container.status = "running"
    container.attrs = {"RestartCount": 0}
    container.reload = lambda: None

    container.stats = lambda stream=False: {
        "memory_stats": {
            "usage": 500,
            "limit": 2000,
        },
        "networks": {
            "eth0": {
                "rx_bytes": 1000,
                "tx_bytes": 2000,
            }
        },
        "blkio_stats": {
            "io_service_bytes_recursive": [
                {"op": "Read", "value": 5000},
                {"op": "Write", "value": 3000},
            ]
        },
    }

    def failing_cpu_collector(*args, **kwargs):
        raise ValueError("Simulated CPU collection failure")

    monkeypatch.setattr(
        docker_collector,
        "collect_cpu_metrics",
        failing_cpu_collector,
    )

    monkeypatch.setattr(
        docker_collector,
        "previous_network",
        {},
    )

    mock_client = SimpleNamespace(
        containers=SimpleNamespace(
            list=lambda all=True: [container]
        )
    )

    records = docker_collector.collect_docker_telemetry(
        mock_client
    )

    metric_names = {
        record.metric_name
        for record in records
    }

    assert "container_running" in metric_names
    assert "container_restart_count" in metric_names
    assert "container_memory_usage" in metric_names
    assert "container_disk_read_bytes" in metric_names
    assert "container_disk_write_bytes" in metric_names

    assert "container_cpu_usage" not in metric_names
