"""True end-to-end integration tests against a real Docker container.

The container is built and started once per session by fixtures in conftest.py.
All tests share a single container so the DB state accumulates across classes —
that's intentional for TestHistory which verifies record counts.

Run these tests with Docker available:
    uv run pytest apps/api/tests/integration/test_live_api.py -v --timeout=300
"""

import csv
import io
import json
import subprocess
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import httpx
import pytest
from testcontainers.core.container import DockerContainer
from websockets.sync.client import connect

# The image build (up to 600 s) and the container's startup (up to 150 s) are declared in the
# fixtures; the global --timeout is shorter and would cut them off when the machine is busy.
_IMAGE_BUILD_AND_START_SECONDS = 1500
_SYNC_REQUESTS, _SYNC_CLIENTS, _SYNC_P95_SECONDS = 400, 20, 2.0

# One xdist group keeps these on one worker, so the session-scoped image is built and started once.
pytestmark = [
    pytest.mark.integration,
    pytest.mark.image,
    pytest.mark.slow,
    pytest.mark.serial,
    pytest.mark.xdist_group("live_api"),
    pytest.mark.timeout(_IMAGE_BUILD_AND_START_SECONDS),
]


# ---------------------------------------------------------------------------
# Image runtime
# ---------------------------------------------------------------------------

_IMAGE_PYTHON_PREFIX = "/usr/local"
_IMAGE_PYTHON_VERSION = "3.13"
_PROBE = (
    "import os, sys; "
    "print(sys.base_prefix, f'{sys.version_info.major}.{sys.version_info.minor}', os.getuid())"
)


@pytest.fixture(scope="module")
def runtime_probe(built_image: str) -> tuple[str, str, int]:
    """Return the app interpreter's base prefix, its version and the container's user ID."""
    output = subprocess.run(
        ["docker", "run", "--rm", built_image, "python", "-c", _PROBE],
        check=True,
        capture_output=True,
        text=True,
        timeout=120,
    ).stdout.split()
    return output[0], output[1], int(output[2])


class TestImageRuntime:
    def test_app_uses_the_image_interpreter(self, runtime_probe: tuple[str, str, int]) -> None:
        assert runtime_probe[:2] == (_IMAGE_PYTHON_PREFIX, _IMAGE_PYTHON_VERSION)

    def test_app_does_not_run_as_root(self, runtime_probe: tuple[str, str, int]) -> None:
        assert runtime_probe[2] != 0

    @pytest.mark.parametrize(
        "probe",
        [
            pytest.param("import cv2, sqlite3, ssl", id="native-libraries"),
            pytest.param(
                "import ssl; assert ssl.create_default_context().get_ca_certs()",
                id="trusted-roots",
            ),
            pytest.param(
                "import shutil; assert not any(map(shutil.which, ('sh', 'bash', 'rpm', 'dnf')))",
                id="no-shell-or-package-manager",
            ),
        ],
    )
    def test_minimal_runtime(self, built_image: str, probe: str) -> None:
        """Check the final image without network access or a writable root filesystem."""
        subprocess.run(
            [
                "docker",
                "run",
                "--rm",
                "--network=none",
                "--read-only",
                built_image,
                "python",
                "-c",
                probe,
            ],
            check=True,
            timeout=120,
        )

    def test_image_has_no_package_manager(self, built_image: str) -> None:
        """Nothing installs packages at runtime, and pip's vendored libraries carry advisories."""
        base_python = f"{_IMAGE_PYTHON_PREFIX}/bin/python"

        result = subprocess.run(
            ["docker", "run", "--rm", "--entrypoint", base_python, built_image, "-m", "pip"],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )

        assert "No module named pip" in result.stderr


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------


class TestHealth:
    def test_health_returns_200(self, client: httpx.Client) -> None:
        resp = client.get("/health")
        assert resp.status_code == 200

    def test_health_response_schema(self, client: httpx.Client) -> None:
        data = client.get("/health").json()
        assert data["status"] == "healthy"
        assert isinstance(data["models_loaded"], int)
        assert "current_model" in data
        assert data["compute_device"] in {"gpu", "cpu"}
        assert isinstance(data["gpu_count"], int)


# ---------------------------------------------------------------------------
# Model management
# ---------------------------------------------------------------------------


class TestModelManagement:
    def test_list_models_returns_at_least_one_model(self, client: httpx.Client) -> None:
        data = client.get("/api/v1/models").json()
        assert len(data["models"]) >= 1

    def test_current_model_is_set(self, client: httpx.Client) -> None:
        data = client.get("/api/v1/models").json()
        assert data["current_model"] is not None
        assert len(data["current_model"]) > 0

    def test_get_model_info_by_name(self, client: httpx.Client) -> None:
        current = client.get("/api/v1/models").json()["current_model"]
        resp = client.get(f"/api/v1/models/{current}")
        assert resp.status_code == 200
        data = resp.json()
        assert "name" in data
        assert "num_classes" in data
        assert "input_shape" in data

    def test_get_nonexistent_model_returns_404(self, client: httpx.Client) -> None:
        resp = client.get("/api/v1/models/does_not_exist")
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Predictions
# ---------------------------------------------------------------------------


class TestPredictions:
    def test_predict_valid_image_returns_200(self, client: httpx.Client, test_jpeg: bytes) -> None:
        resp = client.post(
            "/api/v1/predict",
            files={"file": ("test.jpg", test_jpeg, "image/jpeg")},
        )
        assert resp.status_code == 200

    def test_predict_response_schema(self, client: httpx.Client, test_jpeg: bytes) -> None:
        data = client.post(
            "/api/v1/predict",
            files={"file": ("test.jpg", test_jpeg, "image/jpeg")},
        ).json()
        assert isinstance(data["class_name"], str)
        assert isinstance(data["confidence"], float)
        assert 0.0 <= data["confidence"] <= 1.0
        assert isinstance(data["probabilities"], dict)
        assert isinstance(data["model_name"], str)

    def test_predict_probabilities_sum_to_one(self, client: httpx.Client, test_jpeg: bytes) -> None:
        data = client.post(
            "/api/v1/predict",
            files={"file": ("test.jpg", test_jpeg, "image/jpeg")},
        ).json()
        total = sum(data["probabilities"].values())
        assert abs(total - 1.0) < 0.01

    def test_predict_without_file_returns_422(self, client: httpx.Client) -> None:
        resp = client.post("/api/v1/predict")
        assert resp.status_code == 422

    def test_predict_non_image_returns_400(self, client: httpx.Client) -> None:
        resp = client.post(
            "/api/v1/predict",
            files={"file": ("test.txt", b"hello world", "text/plain")},
        )
        assert resp.status_code == 400


# ---------------------------------------------------------------------------
# Security
# ---------------------------------------------------------------------------


class TestSecurity:
    def test_oversized_file_returns_413(self, client: httpx.Client) -> None:
        # 11 MB > 10 MB default limit
        big_payload = b"\xff\xd8\xff" + b"\x00" * (11 * 1024 * 1024)
        resp = client.post(
            "/api/v1/predict",
            files={"file": ("big.jpg", big_payload, "image/jpeg")},
        )
        assert resp.status_code == 413

    def test_path_traversal_returns_403(self, client: httpx.Client) -> None:
        resp = client.post(
            "/api/v1/models/load",
            json={"model_path": "../../etc/passwd"},
        )
        assert resp.status_code == 403

    def test_garbage_bytes_as_image_returns_400(self, client: httpx.Client) -> None:
        resp = client.post(
            "/api/v1/predict",
            files={"file": ("garbage.jpg", b"not-an-image", "image/jpeg")},
        )
        assert resp.status_code == 400

    def test_empty_content_type_returns_400(self, client: httpx.Client) -> None:
        resp = client.post(
            "/api/v1/predict",
            files={"file": ("test.bin", b"\x00" * 100, "")},
        )
        assert resp.status_code == 400


# ---------------------------------------------------------------------------
# History
# ---------------------------------------------------------------------------


_HISTORY_PAGE_SIZE = 100
_EXPORT_REQUESTS, _EXPORT_CLIENTS, _EXPORT_P95_SECONDS = 400, 20, 2.0


class TestHistory:
    def test_history_migration_on_empty_and_previous_schema(self, built_image: str) -> None:
        """Verify both migration paths using the SQLite and Alembic versions shipped to users."""
        probe = ["python", "tests/integration/history_migration.py"]
        with DockerContainer(built_image).with_command(probe) as container:
            result = container.get_wrapped_container().wait(timeout=_IMAGE_BUILD_AND_START_SECONDS)
            assert result["StatusCode"] == 0, container.get_logs()

    def test_history_endpoint_returns_200(self, client: httpx.Client) -> None:
        resp = client.get("/api/v1/history")
        assert resp.status_code == 200

    def test_predict_increments_history(self, client: httpx.Client, test_jpeg: bytes) -> None:
        # Make a prediction so there is at least one record.
        predict_resp = client.post(
            "/api/v1/predict",
            files={"file": ("incr.jpg", test_jpeg, "image/jpeg")},
        )
        assert predict_resp.status_code == 200

        history_resp = client.get("/api/v1/history")
        assert history_resp.status_code == 200
        data = history_resp.json()
        # Response has either a `total` field or a non-empty predictions list.
        assert data.get("total", len(data.get("predictions", []))) >= 1

    def test_exports_match_history_pages_under_load(self, client: httpx.Client) -> None:
        """Compare concurrent CSV and JSON downloads with a complete two-page traversal."""
        model = uuid.uuid4().hex
        records = [
            {
                "image_name": f"sample-{i}.png",
                "model_name": model,
                "predicted_class": "cat",
                "confidence": 1.0,
                "probabilities": {"cat": 1.0},
            }
            for i in range(_HISTORY_PAGE_SIZE + 1)
        ]
        saved = client.post("/api/v1/history/sync", json={"predictions": records})
        assert saved.raise_for_status().json()["synced"] == len(records)
        params = {"model_name": model, "limit": str(_HISTORY_PAGE_SIZE)}
        first = client.get("/api/v1/history", params=params).raise_for_status().json()
        assert len(first["predictions"]) == _HISTORY_PAGE_SIZE
        assert first["next_cursor"]
        second = client.get("/api/v1/history", params={**params, "cursor": first["next_cursor"]})
        last = second.raise_for_status().json()
        assert last["next_cursor"] is None
        expected = [row["id"] for row in first["predictions"] + last["predictions"]]
        assert len(expected) == len(set(expected)) == len(records)

        def measure(index: int) -> float:
            """Include every response in the latency sample and require exact ordering."""
            kind = "csv" if index % 2 else "json"
            response = client.get(
                "/api/v1/history/export", params={"model_name": model, "export_format": kind}
            ).raise_for_status()
            rows = response.json() if kind == "json" else csv.DictReader(io.StringIO(response.text))
            assert [int(row["id"]) for row in rows] == expected
            return response.elapsed.total_seconds()

        with ThreadPoolExecutor(_EXPORT_CLIENTS) as pool:
            seconds = sorted(pool.map(measure, range(_EXPORT_REQUESTS)))
        assert seconds[int(len(seconds) * 0.95)] < _EXPORT_P95_SECONDS

    def test_concurrent_first_import(self, client: httpx.Client) -> None:
        """Concurrent first submissions count one insert and report every other copy skipped."""
        session = uuid.uuid4().hex
        gate = Barrier(_SYNC_CLIENTS, timeout=client.timeout.read)

        def submit(index: int) -> tuple[int, int]:
            """Start all writers together with a distinct name for the same content."""
            row = {
                "image_name": f"first-{index}.png",
                "model_name": "sync-model",
                "predicted_class": "cat",
                "confidence": 1.0,
                "probabilities": {"cat": 1.0},
                "image_hash": session,
                "user_session": session,
            }
            gate.wait()
            response = client.post("/api/v1/history/sync", json={"predictions": [row]})
            result = response.raise_for_status().json()
            assert result["errors"] == []
            return result["synced"], result["skipped"]

        with ThreadPoolExecutor(_SYNC_CLIENTS) as pool:
            outcomes = list(pool.map(submit, range(_SYNC_CLIENTS)))
        assert outcomes.count((1, 0)) == 1
        assert outcomes.count((0, 1)) == _SYNC_CLIENTS - 1
        winner = outcomes.index((1, 0))
        history = client.get("/api/v1/history", params={"user_session": session})
        archive = history.raise_for_status().json()
        assert archive["total"] == 1
        assert archive["predictions"][0]["image_name"] == f"first-{winner}.png"

    def test_synced_unicode_receipt(self, client: httpx.Client) -> None:
        """Preserve a valid sibling and return safe errors for malformed escaped strings."""
        record = {
            "image_name": "valid-🧠.jpg",
            "image_hash": uuid.uuid4().hex,
            "model_name": "sync-model",
            "predicted_class": "cat",
            "confidence": 1.0,
            "probabilities": {"cat": 1.0},
        }
        batch = [dict(record, image_hash="\ud800"), record, dict(record, image_name="\udfff")]
        for synced, skipped in ((1, 0), (0, 1)):
            response = client.post(
                "/api/v1/history/sync",
                content=json.dumps({"predictions": batch}),
                headers={"Content-Type": "application/json"},
            )
            receipt = response.raise_for_status().json()
            assert (receipt["synced"], receipt["skipped"]) == (synced, skipped)
            assert receipt["errors"] == [
                {"prediction": record["image_name"], "error": "Could not be saved"},
                {"prediction": "unknown", "error": "Could not be saved"},
            ]

    def test_partial_history_sync_replay(self, client: httpx.Client) -> None:
        """Persist only the first valid copy and leave repeated uploads idempotent by hash."""
        session = uuid.uuid4().hex
        record = {
            "image_name": "first.png",
            "model_name": "sync-model",
            "predicted_class": "cat",
            "confidence": 1.0,
            "probabilities": {"cat": 1.0},
            "image_hash": session,
            "user_session": session,
        }
        rows = [
            dict(record, image_name="invalid.png", confidence=None),
            record,
            dict(record, image_name="duplicate.png"),
        ]
        for synced, skipped in ((1, 1), (0, 2)):
            response = client.post("/api/v1/history/sync", json={"predictions": rows})
            data = response.raise_for_status().json()
            assert data["errors"] == [{"prediction": "invalid.png", "error": "Could not be saved"}]
            assert (data["synced"], data["skipped"], data["total_processed"]) == (
                synced,
                skipped,
                3,
            )

        def replay(_: int) -> float:
            """Measure repeated browser uploads after the initial write has committed."""
            response = client.post("/api/v1/history/sync", json={"predictions": [record]})
            result = response.raise_for_status().json()
            assert (result["synced"], result["skipped"], result["errors"]) == (0, 1, [])
            return response.elapsed.total_seconds()

        with ThreadPoolExecutor(_SYNC_CLIENTS) as pool:
            seconds = sorted(pool.map(replay, range(_SYNC_REQUESTS)))
        assert seconds[int(len(seconds) * 0.95)] < _SYNC_P95_SECONDS
        history = client.get("/api/v1/history", params={"user_session": session})
        stored = history.raise_for_status().json()
        assert stored["total"] == 1
        assert [row["image_name"] for row in stored["predictions"]] == ["first.png"]

    @pytest.mark.parametrize(
        ("sent", "invalid", "kind"),
        [
            pytest.param(
                "2026-05-01T00:15:00+05:30", "0001-01-01T00:00:00+01:00", "csv", id="east"
            ),
            pytest.param(
                "2026-05-01T23:30:00-04:00", "9999-12-31T23:59:59-01:00", "json", id="west"
            ),
        ],
    )
    def test_history_offset_export(
        self, client: httpx.Client, sent: str, invalid: str, kind: str
    ) -> None:
        """Filter by the browser timestamp after a rejected row and a successful sync."""
        model = uuid.uuid4().hex
        record = {
            "image_name": "valid.png",
            "model_name": model,
            "predicted_class": "cat",
            "confidence": 1.0,
            "probabilities": {"cat": 1.0},
            "timestamp": sent,
        }
        rows = [dict(record, image_name="invalid.png", timestamp=invalid), record]
        sync = client.post("/api/v1/history/sync", json={"predictions": rows}).raise_for_status()
        assert sync.json()["synced"] == 1
        assert sync.json()["errors"] == [
            {"prediction": "invalid.png", "error": "Could not be saved"}
        ]
        params = {"model_name": model, "export_format": kind, "start_date": sent, "end_date": sent}
        response = client.get("/api/v1/history/export", params=params).raise_for_status()
        exported = csv.DictReader(io.StringIO(response.text)) if kind == "csv" else response.json()
        assert [item["image_name"] for item in exported] == ["valid.png"]
        refused = client.get("/api/v1/history/export", params={"end_date": invalid})
        assert refused.status_code == 422
        assert refused.headers["content-type"].startswith("application/problem+json")

    def test_history_export_returns_json(self, client: httpx.Client) -> None:
        resp = client.get("/api/v1/history/export?export_format=json")
        assert resp.status_code == 200
        assert "application/json" in resp.headers.get("content-type", "")


# ---------------------------------------------------------------------------
# WebSocket
# ---------------------------------------------------------------------------

_WEBSOCKET_TIMEOUT_SECONDS = 10


class TestWebSocket:
    """FastAPI's test client skips the server's WebSocket library, so these use the real server."""

    def test_ping_is_answered_with_pong(self, api_server: str) -> None:
        # Plaintext only reaches the throwaway local test container.
        url = f"{api_server.replace('http://', 'ws://')}/ws?client_id=live-test"
        with connect(url, open_timeout=_WEBSOCKET_TIMEOUT_SECONDS) as websocket:
            welcome = json.loads(websocket.recv(timeout=_WEBSOCKET_TIMEOUT_SECONDS))
            websocket.send(json.dumps({"type": "ping", "timestamp": 1}))
            reply = json.loads(websocket.recv(timeout=_WEBSOCKET_TIMEOUT_SECONDS))

        assert (welcome["type"], welcome["client_id"]) == ("connected", "live-test")
        assert reply == {"type": "pong", "timestamp": 1}
