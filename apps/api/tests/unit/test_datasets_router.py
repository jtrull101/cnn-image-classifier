"""Unit tests for the datasets router."""

import asyncio
import logging
import zipfile
from datetime import datetime
from pathlib import Path
from threading import Barrier, Event
from unittest.mock import AsyncMock, Mock, patch

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from img_classifier_api.app import app
from img_classifier_api.logging_setup import JsonFormatter
from img_classifier_api.openbao import (
    KaggleCredentials,
    SecretStoreError,
    SecretStoreErrorCode,
)
from img_classifier_api.routers import datasets as datasets_module
from img_classifier_api.routers.datasets import (
    DownloadUrlRequest,
    KaggleDownloadRequest,
    _dataset_name_from_url,
    _safe_dataset_path,
)
from img_classifier_api.safe_extract import ExtractionLimits

pytestmark = pytest.mark.unit


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture(autouse=True)
def clear_download_jobs():
    """Ensure a clean download_jobs store for every test."""
    datasets_module.download_jobs.clear()
    yield
    datasets_module.download_jobs.clear()


@pytest.fixture
def datasets_dir(tmp_path):
    """Patch _datasets_dir to use a temp directory."""
    with patch("img_classifier_api.routers.datasets._datasets_dir", return_value=tmp_path):
        yield tmp_path


# ---------------------------------------------------------------------------
# Helper tests
# ---------------------------------------------------------------------------


class TestDatasetNameFromUrl:
    def test_strips_zip_extension(self):
        assert _dataset_name_from_url("https://example.com/data.zip", None) == "data"

    def test_strips_tar_gz_extension(self):
        assert _dataset_name_from_url("https://example.com/data.tar.gz", None) == "data"

    def test_strips_tgz_extension(self):
        assert _dataset_name_from_url("https://example.com/data.tgz", None) == "data"

    def test_no_extension_returns_filename(self):
        assert _dataset_name_from_url("https://example.com/mydata", None) == "mydata"

    def test_override_takes_priority(self):
        assert _dataset_name_from_url("https://example.com/data.zip", "custom") == "custom"

    def test_trailing_slash_stripped(self):
        assert _dataset_name_from_url("https://example.com/data.zip/", None) == "data"


class TestSafeDatasetPath:
    def test_valid_name(self, tmp_path):
        result = _safe_dataset_path(tmp_path, "my_dataset")
        assert result == (tmp_path / "my_dataset").resolve()

    def test_path_traversal_raises(self, tmp_path):
        with pytest.raises(HTTPException, match="Invalid dataset name"):
            _safe_dataset_path(tmp_path, "../secret")


# ---------------------------------------------------------------------------
# GET /api/v1/datasets
# ---------------------------------------------------------------------------


class TestListDatasets:
    def test_empty_when_no_datasets_dir(self, client, tmp_path):
        missing = tmp_path / "no_datasets"
        with patch("img_classifier_api.routers.datasets._datasets_dir", return_value=missing):
            response = client.get("/api/v1/datasets")
        assert response.status_code == 200
        data = response.json()
        assert data["datasets"] == []
        assert data["total"] == 0

    def test_lists_subdirectories(self, client, tmp_path):
        (tmp_path / "cats").mkdir()
        (tmp_path / "dogs").mkdir()
        (tmp_path / "cats" / "img1.jpg").touch()
        with patch("img_classifier_api.routers.datasets._datasets_dir", return_value=tmp_path):
            response = client.get("/api/v1/datasets")
        data = response.json()
        assert data["total"] == 2
        names = [d["name"] for d in data["datasets"]]
        assert "cats" in names
        assert "dogs" in names

    def test_does_not_list_files(self, client, tmp_path):
        (tmp_path / "file.txt").touch()
        (tmp_path / "actual_dataset").mkdir()
        with patch("img_classifier_api.routers.datasets._datasets_dir", return_value=tmp_path):
            response = client.get("/api/v1/datasets")
        data = response.json()
        assert data["total"] == 1
        assert data["datasets"][0]["name"] == "actual_dataset"

    def test_num_items_counts_contents(self, client, tmp_path):
        ds = tmp_path / "myds"
        ds.mkdir()
        (ds / "a").touch()
        (ds / "b").touch()
        with patch("img_classifier_api.routers.datasets._datasets_dir", return_value=tmp_path):
            response = client.get("/api/v1/datasets")
        assert response.json()["datasets"][0]["num_items"] == 2

    def test_datasets_dir_path_in_response(self, client, tmp_path):
        with patch("img_classifier_api.routers.datasets._datasets_dir", return_value=tmp_path):
            response = client.get("/api/v1/datasets")
        assert response.json()["datasets_dir"] == str(tmp_path)


# ---------------------------------------------------------------------------
# POST /api/v1/datasets/download/url
# ---------------------------------------------------------------------------


class TestDownloadDatasetFromUrl:
    @pytest.mark.parametrize("suffix", ["", "/", "/?signature=private-value#section"])
    def test_host_only_download(self, suffix: str) -> None:
        """A URL without a filename retains the host as its safe local default."""
        url = f"https://example.com{suffix}"
        assert datasets_module._url_filename(url) == "example.com"
        assert _dataset_name_from_url(url, None) == "example.com"

    def test_queues_job(self, client):
        with patch("img_classifier_api.routers.datasets._run_url_download"):
            response = client.post(
                "/api/v1/datasets/download/url",
                json={"url": "https://example.com/data.zip"},
            )
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "queued"
        assert "job_id" in data
        assert data["message"] != ""

    def test_job_stored_in_memory(self, client):
        with patch("img_classifier_api.routers.datasets._run_url_download"):
            response = client.post(
                "/api/v1/datasets/download/url",
                json={"url": "https://example.com/data.zip"},
            )
        job_id = response.json()["job_id"]
        assert job_id in datasets_module.download_jobs

    def test_default_extract_true(self, client):
        with patch("img_classifier_api.routers.datasets._run_url_download"):
            response = client.post(
                "/api/v1/datasets/download/url",
                json={"url": "https://example.com/data.zip"},
            )
        assert response.status_code == 200

    def test_accepts_authorization_field(self, client):
        with patch("img_classifier_api.routers.datasets._run_url_download"):
            response = client.post(
                "/api/v1/datasets/download/url",
                json={
                    "url": "https://example.com/data.zip",
                    "authorization": "Bearer mytoken",
                },
            )
        assert response.status_code == 200


# ---------------------------------------------------------------------------
# POST /api/v1/datasets/download/kaggle
# ---------------------------------------------------------------------------


_CREDENTIALS = KaggleCredentials(username="user", key="key123")


def _vault_returns(credentials: KaggleCredentials = _CREDENTIALS):
    """Patch the OpenBao lookup the Kaggle endpoint makes."""
    return patch(
        "img_classifier_api.routers.datasets.fetch_kaggle_credentials",
        new=AsyncMock(return_value=credentials),
    )


class TestDownloadDatasetFromKaggle:
    @pytest.mark.parametrize("code", list(SecretStoreErrorCode), ids=lambda c: c.value)
    def test_503_with_typed_code_when_secret_store_fails(self, client, code):
        failing = AsyncMock(side_effect=SecretStoreError(code, "fix it"))
        with patch("img_classifier_api.routers.datasets.fetch_kaggle_credentials", new=failing):
            response = client.post("/api/v1/datasets/download/kaggle", json={"dataset": "o/d"})
        body = response.json()
        assert (response.status_code, body["code"], body["detail"]) == (503, code.value, "fix it")
        assert not any(
            job.message == "Kaggle download queued"
            for job in datasets_module.download_jobs.values()
        )

    def test_request_body_no_longer_accepts_credentials(self, client):
        with _vault_returns(), patch("img_classifier_api.routers.datasets._run_kaggle_download"):
            response = client.post(
                "/api/v1/datasets/download/kaggle", json={"dataset": "o/d", "kaggle_key": "x"}
            )
        assert response.status_code == 200
        assert "kaggle_key" not in datasets_module.KaggleDownloadRequest.model_fields

    def test_background_task_receives_the_vault_credentials(self, client):
        with (
            _vault_returns(),
            patch("img_classifier_api.routers.datasets._run_kaggle_download") as run,
        ):
            client.post("/api/v1/datasets/download/kaggle", json={"dataset": "o/d"})
        assert run.call_args.args[2] == _CREDENTIALS

    def test_queues_job(self, client):
        with _vault_returns(), patch("img_classifier_api.routers.datasets._run_kaggle_download"):
            response = client.post(
                "/api/v1/datasets/download/kaggle",
                json={
                    "dataset": "owner/my-dataset",
                },
            )
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "queued"
        assert "job_id" in data

    def test_400_when_dataset_missing_slash(self, client):
        response = client.post(
            "/api/v1/datasets/download/kaggle",
            json={
                "dataset": "nodash",
            },
        )
        assert response.status_code == 400

    def test_job_stored_in_memory(self, client):
        with _vault_returns(), patch("img_classifier_api.routers.datasets._run_kaggle_download"):
            response = client.post(
                "/api/v1/datasets/download/kaggle",
                json={
                    "dataset": "owner/dataset",
                },
            )
        job_id = response.json()["job_id"]
        assert job_id in datasets_module.download_jobs


# ---------------------------------------------------------------------------
# GET /api/v1/datasets/download/{job_id}
# ---------------------------------------------------------------------------


class TestGetDownloadStatus:
    def _insert_job(self, job_id: str = "test-job", status: str = "queued") -> dict:
        job = {
            "job_id": job_id,
            "status": status,
            "message": "Download queued",
            "dataset_name": None,
            "dataset_path": None,
            "error": None,
            "created_at": datetime.now(),
            "completed_at": None,
        }
        datasets_module.download_jobs.add(
            job_id, datasets_module.DownloadStatusResponse.model_validate(job)
        )
        return job

    def test_returns_job_status(self, client):
        self._insert_job("abc", "running")
        response = client.get("/api/v1/datasets/download/abc")
        assert response.status_code == 200
        data = response.json()
        assert data["job_id"] == "abc"
        assert data["status"] == "running"

    def test_404_for_unknown_job(self, client):
        response = client.get("/api/v1/datasets/download/does-not-exist")
        assert response.status_code == 404

    def test_all_fields_present(self, client):
        self._insert_job("xyz", "completed")
        data = client.get("/api/v1/datasets/download/xyz").json()
        for field in ("job_id", "status", "message", "dataset_name", "dataset_path", "error"):
            assert field in data


# ---------------------------------------------------------------------------
# DELETE /api/v1/datasets/{dataset_name}
# ---------------------------------------------------------------------------


class TestDeleteDataset:
    def test_deletes_existing_dataset(self, client, tmp_path):
        ds = tmp_path / "cats"
        ds.mkdir()
        with patch("img_classifier_api.routers.datasets._datasets_dir", return_value=tmp_path):
            response = client.delete("/api/v1/datasets/cats")
        assert response.status_code == 200
        assert not ds.exists()

    def test_returns_message_response(self, client, tmp_path):
        (tmp_path / "dogs").mkdir()
        with patch("img_classifier_api.routers.datasets._datasets_dir", return_value=tmp_path):
            data = client.delete("/api/v1/datasets/dogs").json()
        assert "message" in data

    def test_404_when_dataset_missing(self, client, tmp_path):
        with patch("img_classifier_api.routers.datasets._datasets_dir", return_value=tmp_path):
            response = client.delete("/api/v1/datasets/nonexistent")
        assert response.status_code == 404

    def test_400_when_not_a_directory(self, client, tmp_path):
        (tmp_path / "file.txt").touch()
        with patch("img_classifier_api.routers.datasets._datasets_dir", return_value=tmp_path):
            response = client.delete("/api/v1/datasets/file.txt")
        assert response.status_code == 400


# ---------------------------------------------------------------------------
# Background task: _run_url_download
# ---------------------------------------------------------------------------


class TestRunUrlDownload:
    @pytest.mark.parametrize(
        "suffix",
        [
            pytest.param("", id="plain"),
            pytest.param("?signature=private-value", id="signed"),
            pytest.param("?key=private/path#section", id="query-with-slash"),
        ],
    )
    async def test_marks_completed_on_success(self, tmp_path, suffix):
        """Fetch the signed URL intact without persisting its query or fragment."""
        job_id = "url-ok"
        datasets_module.download_jobs.add(
            job_id,
            datasets_module.DownloadStatusResponse.model_validate(
                {
                    "job_id": job_id,
                    "status": "queued",
                    "message": "queued",
                    "dataset_name": None,
                    "dataset_path": None,
                    "error": None,
                    "created_at": datetime.now(),
                    "completed_at": None,
                }
            ),
        )

        # Create a real zip file in a separate dir (not in datasets_dir) to avoid same-file error
        src_dir = tmp_path / "src"
        src_dir.mkdir()
        zip_src = src_dir / "data.zip"
        with zipfile.ZipFile(zip_src, "w") as zf:
            zf.writestr("img1.jpg", b"fake")

        datasets_dir = tmp_path / "datasets"
        datasets_dir.mkdir()
        request = DownloadUrlRequest(url=f"https://example.com/data.zip{suffix}")

        def fake_download(url: str, dest: Path, headers: dict) -> None:
            import shutil

            assert url == request.url
            assert dest.parent == datasets_dir
            assert dest != datasets_dir / "data.zip"
            assert "private" not in dest.name
            shutil.copy(zip_src, dest)

        with (
            patch("img_classifier_api.routers.datasets._datasets_dir", return_value=datasets_dir),
            patch("img_classifier_api.routers.datasets._download_file", side_effect=fake_download),
        ):
            await datasets_module._run_url_download(job_id, request)

        job = datasets_module.download_jobs.get(job_id)
        assert job.status == "completed"
        assert job.dataset_name == "data"
        assert job.dataset_path == str(datasets_dir / "data")
        assert job.completed_at is not None

    async def test_marks_failed_on_exception(self, tmp_path, caplog):
        """Origin exceptions can contain signed URLs and must stay out of logs."""
        job_id = "url-fail"
        datasets_module.download_jobs.add(
            job_id,
            datasets_module.DownloadStatusResponse.model_validate(
                {
                    "job_id": job_id,
                    "status": "queued",
                    "message": "queued",
                    "dataset_name": None,
                    "dataset_path": None,
                    "error": None,
                    "created_at": datetime.now(),
                    "completed_at": None,
                }
            ),
        )

        request = DownloadUrlRequest(url="https://example.com/data.zip")

        with (
            patch("img_classifier_api.routers.datasets._datasets_dir", return_value=tmp_path),
            patch(
                "img_classifier_api.routers.datasets._download_file",
                side_effect=RuntimeError("https://example.com/data.zip?signature=private-value"),
            ),
        ):
            await datasets_module._run_url_download(job_id, request)

        job = datasets_module.download_jobs.get(job_id)
        assert job.status == "failed"
        assert job.error == "Download failed"
        assert "private-value" not in caplog.text
        assert "RuntimeError" in caplog.text
        assert job.completed_at is not None

    async def test_skips_extraction_when_extract_false(self, tmp_path):
        job_id = "url-noextract"
        datasets_module.download_jobs.add(
            job_id,
            datasets_module.DownloadStatusResponse.model_validate(
                {
                    "job_id": job_id,
                    "status": "queued",
                    "message": "queued",
                    "dataset_name": None,
                    "dataset_path": None,
                    "error": None,
                    "created_at": datetime.now(),
                    "completed_at": None,
                }
            ),
        )

        src_dir = tmp_path / "src"
        src_dir.mkdir()
        zip_src = src_dir / "data.zip"
        with zipfile.ZipFile(zip_src, "w") as zf:
            zf.writestr("img1.jpg", b"fake")

        datasets_dir = tmp_path / "datasets"
        datasets_dir.mkdir()
        request = DownloadUrlRequest(url="https://example.com/data.zip", extract=False)

        def fake_download(url: str, dest: Path, headers: dict) -> None:
            import shutil

            shutil.copy(zip_src, dest)

        with (
            patch("img_classifier_api.routers.datasets._datasets_dir", return_value=datasets_dir),
            patch("img_classifier_api.routers.datasets._download_file", side_effect=fake_download),
        ):
            await datasets_module._run_url_download(job_id, request)

        job = datasets_module.download_jobs.get(job_id)
        assert job.status == "completed"
        # File should remain as-is, not extracted
        assert job.dataset_path is not None
        assert job.dataset_path.endswith("data.zip")


# ---------------------------------------------------------------------------
# Background task: _run_kaggle_download
# ---------------------------------------------------------------------------


class TestRunKaggleDownload:
    async def test_marks_completed_on_success(self, tmp_path):
        job_id = "kaggle-ok"
        datasets_module.download_jobs.add(
            job_id,
            datasets_module.DownloadStatusResponse.model_validate(
                {
                    "job_id": job_id,
                    "status": "queued",
                    "message": "queued",
                    "dataset_name": None,
                    "dataset_path": None,
                    "error": None,
                    "created_at": datetime.now(),
                    "completed_at": None,
                }
            ),
        )

        src_dir = tmp_path / "src"
        src_dir.mkdir()
        zip_src = src_dir / "alzheimers.zip"
        with zipfile.ZipFile(zip_src, "w") as zf:
            zf.writestr("img1.jpg", b"fake")

        datasets_dir = tmp_path / "datasets"
        datasets_dir.mkdir()
        request = KaggleDownloadRequest(
            dataset="neuroimaging/alzheimers",
        )

        def fake_download(url: str, dest: Path, headers: dict) -> None:
            import shutil

            assert "Basic" in headers.get("Authorization", "")
            shutil.copy(zip_src, dest)

        with (
            patch("img_classifier_api.routers.datasets._datasets_dir", return_value=datasets_dir),
            patch("img_classifier_api.routers.datasets._download_file", side_effect=fake_download),
        ):
            await datasets_module._run_kaggle_download(job_id, request, _CREDENTIALS)

        job = datasets_module.download_jobs.get(job_id)
        assert job.status == "completed"
        assert job.dataset_name == "alzheimers"
        assert job.completed_at is not None

    async def test_marks_failed_on_exception(self, tmp_path):
        job_id = "kaggle-fail"
        datasets_module.download_jobs.add(
            job_id,
            datasets_module.DownloadStatusResponse.model_validate(
                {
                    "job_id": job_id,
                    "status": "queued",
                    "message": "queued",
                    "dataset_name": None,
                    "dataset_path": None,
                    "error": None,
                    "created_at": datetime.now(),
                    "completed_at": None,
                }
            ),
        )

        request = KaggleDownloadRequest(
            dataset="owner/dataset",
        )

        with (
            patch("img_classifier_api.routers.datasets._datasets_dir", return_value=tmp_path),
            patch(
                "img_classifier_api.routers.datasets._download_file",
                side_effect=RuntimeError("auth failed"),
            ),
        ):
            await datasets_module._run_kaggle_download(job_id, request, _CREDENTIALS)

        job = datasets_module.download_jobs.get(job_id)
        assert job.status == "failed"
        assert job.error == "Download failed"

    async def test_uses_basic_auth_header(self, tmp_path):
        """Kaggle download must send a Basic auth header derived from username:key."""
        import base64

        job_id = "kaggle-auth"
        datasets_module.download_jobs.add(
            job_id,
            datasets_module.DownloadStatusResponse.model_validate(
                {
                    "job_id": job_id,
                    "status": "queued",
                    "message": "queued",
                    "dataset_name": None,
                    "dataset_path": None,
                    "error": None,
                    "created_at": datetime.now(),
                    "completed_at": None,
                }
            ),
        )

        src_dir = tmp_path / "src"
        src_dir.mkdir()
        zip_src = src_dir / "ds.zip"
        with zipfile.ZipFile(zip_src, "w") as zf:
            zf.writestr("f.txt", b"x")

        datasets_dir = tmp_path / "datasets"
        datasets_dir.mkdir()
        captured_headers: dict = {}

        def fake_download(url: str, dest: Path, headers: dict) -> None:
            import shutil

            captured_headers.update(headers)
            shutil.copy(zip_src, dest)

        request = KaggleDownloadRequest(
            dataset="owner/ds",
        )

        with (
            patch("img_classifier_api.routers.datasets._datasets_dir", return_value=datasets_dir),
            patch("img_classifier_api.routers.datasets._download_file", side_effect=fake_download),
        ):
            await datasets_module._run_kaggle_download(job_id, request, _CREDENTIALS)

        auth = captured_headers.get("Authorization", "")
        assert auth.startswith("Basic ")
        decoded = base64.b64decode(auth[len("Basic ") :]).decode()
        assert decoded == "user:key123"


@pytest.mark.parametrize("source", ["url", "kaggle"])
async def test_an_oversized_archive_fails_the_job_and_leaves_nothing(
    datasets_dir: Path, monkeypatch: pytest.MonkeyPatch, source: str
) -> None:
    """Neither the archive nor a half-made dataset stays on disk."""
    monkeypatch.setenv("IMG_CLASSIFIER_MAX_EXTRACT_BYTES", "5")

    def _fake_download(url: str, destination: Path, headers: dict[str, str]) -> None:
        with zipfile.ZipFile(destination, "w") as archive:
            archive.writestr("image.jpg", b"123456")

    datasets_module.download_jobs.add(
        "job",
        datasets_module.DownloadStatusResponse.model_validate(
            {
                "job_id": "job",
                "status": "queued",
                "message": None,
                "dataset_name": None,
                "dataset_path": None,
                "error": None,
                "created_at": datetime.now(),
                "completed_at": None,
            }
        ),
    )
    with patch.object(datasets_module, "_download_file", side_effect=_fake_download):
        if source == "url":
            request = DownloadUrlRequest(url="https://example.com/big.zip")
            await datasets_module._run_url_download("job", request)
        else:
            await datasets_module._run_kaggle_download(
                "job",
                KaggleDownloadRequest(dataset="owner/big"),
                KaggleCredentials(username="user", key="key"),
            )

    job = datasets_module.download_jobs.get("job")
    assert (job.status, job.error) == ("failed", "The archive unpacks to more than 5 bytes")
    assert list(datasets_dir.iterdir()) == []


@pytest.mark.parametrize("failure", [False, True], ids=["both-succeed", "partial-failure"])
async def test_signed_downloads_have_independent_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: bool
) -> None:
    """Jobs for distinct signed objects cannot overwrite or remove each other's data."""
    names = ("first", "second")
    ready = Barrier(len(names))

    def origin(url: str, destination: Path, headers: dict[str, str]) -> None:
        """Overlap both writes before letting one origin abort its response."""
        value = url.split("=")[-1]
        destination.write_text(value)
        ready.wait(timeout=10)
        if failure and value == "second":
            destination.unlink()
            raise OSError("interrupted")

    monkeypatch.setattr(datasets_module, "_download_file", origin)
    monkeypatch.setattr(datasets_module, "_datasets_dir", lambda: tmp_path)
    for name in names:
        datasets_module.download_jobs.add(
            name,
            datasets_module.DownloadStatusResponse.model_validate(
                {
                    "job_id": name,
                    "status": "queued",
                    "created_at": datetime.now(),
                    "message": None,
                    "dataset_name": None,
                    "dataset_path": None,
                    "error": None,
                    "completed_at": None,
                }
            ),
        )
    await asyncio.gather(
        *(
            datasets_module._run_url_download(
                name,
                DownloadUrlRequest(url=f"https://example.com/data.bin?key={name}", name=name),
            )
            for name in names
        )
    )
    for name in names:
        job = datasets_module.download_jobs.get(name)
        assert job is not None
        if failure and name == "second":
            assert job.status == "failed"
        else:
            assert job.status == "completed"
            assert job.dataset_path is not None
            assert Path(job.dataset_path).read_text() == name
    assert len(list(tmp_path.iterdir())) == (1 if failure else 2)


@pytest.mark.parametrize("source", ["url", "kaggle"])
async def test_download_cannot_replace_an_existing_archive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: str
) -> None:
    """A second archive cannot overwrite files already served from the first."""
    original = tmp_path / "images"
    original.mkdir()
    sample = original / "image.jpg"
    sample.write_bytes(b"first")

    def origin(url: str, destination: Path, headers: dict[str, str]) -> None:
        """Write a different archive with an overlapping entry."""
        with zipfile.ZipFile(destination, "w") as archive:
            archive.writestr("image.jpg", b"second")

    monkeypatch.setattr(datasets_module, "_download_file", origin)
    monkeypatch.setattr(datasets_module, "_datasets_dir", lambda: tmp_path)
    tasks = datasets_module.BackgroundTasks()
    if source == "url":
        queued = await datasets_module.download_dataset_from_url(
            DownloadUrlRequest(url="https://example.com/images.zip?key=second"), tasks
        )
    else:
        with _vault_returns():
            queued = await datasets_module.download_dataset_from_kaggle(
                KaggleDownloadRequest(dataset="owner/images"), tasks
            )
    await tasks()
    assert sample.read_bytes() == b"first"
    assert (await datasets_module.get_download_status(queued.job_id)).status == "failed"
    assert list(tmp_path.iterdir()) == [original]


@pytest.mark.parametrize("source", ["url", "kaggle"])
async def test_redirect_failures_keep_signed_queries_private(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, source: str
) -> None:
    """Log the HTTP error type and frames without leaking redirected query credentials."""
    token = "private-redirect-value"
    signed = httpx.Request("GET", f"https://cdn.example.com/archive.zip?signature={token}")

    def reject(url: str, destination: Path, headers: dict[str, str]) -> None:
        """Use the actual exception HTTPX raises after following a signed link."""
        httpx.Response(403, request=signed).raise_for_status()

    monkeypatch.setattr(datasets_module, "_download_file", reject)
    monkeypatch.setattr(datasets_module, "_datasets_dir", lambda: tmp_path)
    tasks = datasets_module.BackgroundTasks()
    if source == "url":
        queued = await datasets_module.download_dataset_from_url(
            DownloadUrlRequest(url="https://example.com/archive.zip"), tasks
        )
    else:
        with _vault_returns():
            queued = await datasets_module.download_dataset_from_kaggle(
                KaggleDownloadRequest(dataset="owner/images"), tasks
            )
    await tasks()
    job = await datasets_module.get_download_status(queued.job_id)
    assert job.status == "failed"
    assert job.error == "Download failed"
    assert token not in job.model_dump_json()
    record = next(item for item in caplog.records if item.name == datasets_module.__name__)
    for formatter in (logging.Formatter(), JsonFormatter()):
        line = formatter.format(record)
        assert "HTTPStatusError" in line
        assert queued.job_id in line
        assert token not in line


@pytest.mark.parametrize("failure", [False, True], ids=["complete", "disk-error"])
async def test_archive_stays_private_until_complete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: bool
) -> None:
    """Incomplete files cannot be listed or deleted and a failed job cannot erase a new one."""
    root = tmp_path / "datasets"
    root.mkdir()
    destination = root / "images"
    loop = asyncio.get_running_loop()
    started = asyncio.Event()
    resume = Event()

    def origin(url: str, path: Path, headers: dict[str, str]) -> None:
        """Supply a real ZIP to the normal download worker."""
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("image.jpg", b"first")

    def extract(archive: zipfile.ZipFile, path: Path) -> None:
        """Hold a partially written archive open during listing and deletion."""
        (path / "partial").write_bytes(b"incomplete")
        loop.call_soon_threadsafe(started.set)
        assert resume.wait(timeout=10)
        if failure:
            raise OSError("disk error")
        (path / "partial").unlink()
        archive.extract("image.jpg", path)

    monkeypatch.setattr(datasets_module, "_download_file", origin)
    monkeypatch.setattr(datasets_module, "_datasets_dir", lambda: root)
    monkeypatch.setattr(zipfile.ZipFile, "extractall", extract)
    tasks = datasets_module.BackgroundTasks()
    queued = await datasets_module.download_dataset_from_url(
        DownloadUrlRequest(url="https://example.com/images.zip"), tasks
    )
    worker = asyncio.create_task(tasks())
    try:
        await asyncio.wait_for(started.wait(), timeout=10)
        listing = datasets_module.dataset_page(root, 10, None, 0)
        assert listing.total == 0
        assert not destination.exists()
        with pytest.raises(HTTPException) as missing:
            await datasets_module.delete_dataset("images")
        assert missing.value.status_code == 404
        if failure:
            destination.mkdir()
            (destination / "image.jpg").write_bytes(b"replacement")
    finally:
        resume.set()
        await worker
    job = await datasets_module.get_download_status(queued.job_id)
    assert job.status == ("failed" if failure else "completed")
    assert (destination / "image.jpg").read_bytes() == (b"replacement" if failure else b"first")
    assert list(tmp_path.iterdir()) == [root]
    assert list(root.iterdir()) == [destination]


@pytest.mark.parametrize("reserved", [False, True], ids=["competing-jobs", "empty-reservation"])
async def test_archive_publication_preserves_first_owner(tmp_path: Path, reserved: bool) -> None:
    """Concurrent publishers cannot combine files or replace even an empty directory."""
    destination = tmp_path / "dataset"
    if reserved:
        destination.mkdir()
    publishers = 8
    ready = asyncio.Barrier(publishers)

    async def publish(index: int) -> bool:
        """Try to publish one distinguishable directory once all contenders are ready."""
        staged = tmp_path / str(index)
        staged.mkdir()
        (staged / str(index)).write_text(str(index))
        await ready.wait()
        try:
            await asyncio.to_thread(datasets_module._publish_directory, staged, destination)
        except FileExistsError:
            assert (staged / str(index)).read_text() == str(index)
            return False
        return True

    winners = await asyncio.gather(*(publish(index) for index in range(publishers)))
    if reserved:
        assert not any(winners)
        assert list(destination.iterdir()) == []
    else:
        assert sum(winners) == 1
        winner = str(winners.index(True))
        assert list(destination.iterdir()) == [destination / winner]
        assert (destination / winner).read_text() == winner


@pytest.mark.parametrize("platform", ["win32", "darwin", "linux"])
def test_publish_directory_uses_native_no_replace(platform: str) -> None:
    """Select an exclusive move even on platforms where a plain rename overwrites."""
    source, target = Path("source"), Path("target")
    with (
        patch("sys.platform", platform),
        patch.object(Path, "rename", autospec=True) as rename,
        patch.object(datasets_module.ctypes, "CDLL") as load,
    ):
        libc = load.return_value
        libc.renamex_np.return_value = 0
        libc.renameat2.return_value = 0
        datasets_module._publish_directory(source, target)
    if platform == "win32":
        rename.assert_called_once_with(source, target)
        load.assert_not_called()
    else:
        rename.assert_not_called()
        load.assert_called_once_with(None, use_errno=True)
        if platform == "darwin":
            libc.renamex_np.assert_called_once_with(b"source", b"target", 4)
        else:
            libc.renameat2.assert_called_once_with(-100, b"source", -100, b"target", 1)


@pytest.mark.parametrize("archive", [False, True], ids=["file-unlink", "directory-cleanup"])
@pytest.mark.parametrize("refused", [False, True], ids=["published", "refused"])
async def test_cleanup_error_preserves_publication_outcome(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    archive: bool,
    refused: bool,
) -> None:
    """A staging cleanup fault cannot reverse publication or replace its original failure."""
    root = tmp_path / "datasets"
    root.mkdir()
    target = root / ("images" if archive else "images.zip")

    def origin(url: str, path: Path, headers: dict[str, str]) -> None:
        """Supply data without contacting the URL."""
        if archive:
            with zipfile.ZipFile(path, "w") as contents:
                contents.writestr("image.jpg", b"content")
        else:
            path.write_bytes(b"content")

    monkeypatch.setattr(datasets_module, "_download_file", origin)
    monkeypatch.setattr(datasets_module, "_datasets_dir", lambda: root)
    if refused:
        if archive:
            monkeypatch.setattr(
                datasets_module, "_publish_directory", Mock(side_effect=PermissionError())
            )
        else:
            monkeypatch.setattr(Path, "hardlink_to", Mock(side_effect=PermissionError()))
    cleanup = Mock(side_effect=OSError("private-staging-name"))
    if archive:
        # Let cleanup detach the finalizer before simulating a filesystem failure.
        monkeypatch.setattr(datasets_module.TemporaryDirectory, "_rmtree", cleanup)
    else:
        monkeypatch.setattr(Path, "unlink", cleanup)
    tasks = datasets_module.BackgroundTasks()
    receipt = await datasets_module.download_dataset_from_url(
        DownloadUrlRequest(url="https://example.com/images.zip"), tasks
    )
    await tasks()
    result = await datasets_module.get_download_status(receipt.job_id)
    cleanup.assert_called_once()
    if refused:
        assert result.status == "failed"
        assert not target.exists()
        assert "PermissionError" in caplog.text
    else:
        assert result.status == "completed"
        assert result.dataset_path == str(target)
        assert (target / "image.jpg" if archive else target).read_bytes() == b"content"
    assert caplog.messages.count("Dataset staging cleanup failed: OSError") == 1
    assert "private-staging-name" not in caplog.text


def test_archive_requires_private_destination_on_dataset_volume(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Refuse extraction into a preexisting directory even within private staging."""
    root = tmp_path / "datasets"
    root.mkdir()
    archive = root / "images.zip"
    with zipfile.ZipFile(archive, "w") as contents:
        contents.writestr("image.jpg", b"content")
    extract = datasets_module.extract_zip

    def compete(
        source: Path,
        destination: Path,
        limits: ExtractionLimits,
        *,
        exclusive: bool = False,
    ) -> None:
        """Create a competing directory before the real extraction guard runs."""
        assert destination.parent.parent == tmp_path
        destination.mkdir()
        extract(source, destination, limits, exclusive=exclusive)

    monkeypatch.setattr(datasets_module, "extract_zip", compete)
    with pytest.raises(FileExistsError):
        datasets_module._publish_archive(archive, root / "images")
    assert list(root.iterdir()) == [archive]


def test_transfer_already_removed_its_staging_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Missing staging after a failed transfer requires no further operator cleanup."""

    def interrupt(url: str, staging: Path, headers: dict[str, str]) -> None:
        """Represent a downloader that removes its own partial data."""
        staging.unlink()
        raise ConnectionError("interrupted")

    monkeypatch.setattr(datasets_module, "_download_file", interrupt)
    with pytest.raises(ConnectionError, match="interrupted"):
        datasets_module._publish_download("https://example.com/raw", {}, tmp_path / "raw", None)
    assert not caplog.records
    assert not list(tmp_path.iterdir())
