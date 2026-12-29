"""Unit tests for the predictions router — history saving and compare endpoints."""

import asyncio
from collections.abc import Generator
from unittest.mock import AsyncMock, Mock, patch

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from img_classifier_api.app import app
from img_classifier_api.comparison import EncodedImage
from img_classifier_api.crud.predictions import get_predictions
from img_classifier_api.database import get_db
from img_classifier_api.models.prediction import PredictionHistory
from img_classifier_api.routers.predictions import predict_bytes
from img_classifier_api.schemas import ModelInfo, PredictionResponse

pytestmark = pytest.mark.unit


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def db() -> Generator[Session]:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    PredictionHistory.metadata.create_all(engine)
    _Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = _Session()
    try:
        yield session
    finally:
        session.close()
        PredictionHistory.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture
def client(db: Session) -> Generator[TestClient]:
    def override() -> Generator[Session]:
        yield db

    app.dependency_overrides[get_db] = override
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.pop(get_db, None)


def _fake_model_info(name: str = "test_model") -> ModelInfo:
    return ModelInfo(
        name=name,
        path="/path/model.keras",
        num_classes=2,
        class_names=["cat", "dog"],
        input_shape=[64, 64, 3],
    )


@pytest.mark.parametrize("level", [0, 127, 255], ids=["black", "midtone", "white"])
@pytest.mark.parametrize("shared", [False, True], ids=["single", "comparison"])
def test_single_image_batch(level: int, shared: bool) -> None:
    """Dispatch one normalized image directly to Keras without creating a dataset."""
    application = Mock()
    manager = application.state.model_manager
    manager.get_info.return_value = _fake_model_info()
    model = manager.get_model.return_value
    scores = np.array([[0.25, 0.75]], dtype=np.float32)
    model.predict.return_value = scores
    model.predict_on_batch.return_value = scores
    pixels = np.full((64, 64, 3), level, dtype=np.uint8)
    source = EncodedImage(b"encoded") if shared else b"encoded"
    with patch("cv2.imdecode", return_value=pixels):
        result, contents, image = asyncio.run(predict_bytes(application, source, "test_model"))
    model.predict_on_batch.assert_called_once()
    model.predict.assert_not_called()
    batch = model.predict_on_batch.call_args.args[0]
    np.testing.assert_array_equal(batch, pixels[None].astype(np.float32) / 255.0, strict=True)
    assert result.probabilities == {"cat": 0.25, "dog": 0.75}
    assert result.class_name == "dog"
    assert result.confidence == 0.75
    assert contents == b"encoded"
    assert image is pixels


# ---------------------------------------------------------------------------
# POST /api/v1/predict  — save_to_history=True
# ---------------------------------------------------------------------------


class TestPredictSavesToHistory:
    """Verify the history-saving branch in predict_image."""

    @patch("img_classifier_api.app.model_manager.get_model")
    @patch("img_classifier_api.app.model_manager.get_info")
    @patch("cv2.imencode")
    @patch("cv2.resize")
    @patch("cv2.imdecode")
    def test_creates_history_record(
        self,
        mock_decode: Mock,
        mock_resize: Mock,
        mock_imencode: Mock,
        mock_info: Mock,
        mock_get_model: Mock,
        client: TestClient,
        db: Session,
    ) -> None:
        """A successful prediction with save_to_history=True must persist one record."""
        fake_image = np.zeros((64, 64, 3), dtype=np.uint8)
        mock_decode.return_value = fake_image
        mock_resize.return_value = fake_image
        mock_imencode.return_value = (True, np.zeros(10, dtype=np.uint8))

        mock_model = Mock()
        mock_model.predict_on_batch.return_value = np.array([[0.2, 0.8]])
        mock_get_model.return_value = mock_model
        mock_info.return_value = _fake_model_info()

        assert get_predictions(db) == []

        response = client.post(
            "/api/v1/predict",
            files={"file": ("test.jpg", b"fake-img-data", "image/jpeg")},
        )
        assert response.status_code == 200
        records = get_predictions(db)
        assert len(records) == 1
        assert records[0].model_name == "test_model"
        assert records[0].predicted_class == "dog"

    @patch("img_classifier_api.app.model_manager.get_model")
    @patch("img_classifier_api.app.model_manager.get_info")
    @patch("cv2.imencode")
    @patch("cv2.resize")
    @patch("cv2.imdecode")
    def test_record_stores_image_hash(
        self,
        mock_decode: Mock,
        mock_resize: Mock,
        mock_imencode: Mock,
        mock_info: Mock,
        mock_get_model: Mock,
        client: TestClient,
        db: Session,
    ) -> None:
        """Saved record must have a non-None image_hash (SHA-256 of upload bytes)."""
        fake_image = np.zeros((64, 64, 3), dtype=np.uint8)
        mock_decode.return_value = fake_image
        mock_resize.return_value = fake_image
        mock_imencode.return_value = (True, np.zeros(10, dtype=np.uint8))
        mock_model = Mock()
        mock_model.predict_on_batch.return_value = np.array([[0.9, 0.1]])
        mock_get_model.return_value = mock_model
        mock_info.return_value = _fake_model_info()

        client.post(
            "/api/v1/predict",
            files={"file": ("img.jpg", b"some-bytes", "image/jpeg")},
        )
        record = get_predictions(db)[0]
        assert record.image_hash is not None
        assert len(record.image_hash) == 64  # SHA-256 hex digest

    @patch("img_classifier_api.app.model_manager.get_model")
    @patch("img_classifier_api.app.model_manager.get_info")
    @patch("cv2.imencode")
    @patch("cv2.resize")
    @patch("cv2.imdecode")
    def test_record_stores_thumbnail(
        self,
        mock_decode: Mock,
        mock_resize: Mock,
        mock_imencode: Mock,
        mock_info: Mock,
        mock_get_model: Mock,
        client: TestClient,
        db: Session,
    ) -> None:
        """Saved record must have a base64 image_thumbnail."""
        fake_image = np.zeros((64, 64, 3), dtype=np.uint8)
        mock_decode.return_value = fake_image
        mock_resize.return_value = fake_image
        mock_imencode.return_value = (True, np.array([0xFF, 0xD8], dtype=np.uint8))
        mock_model = Mock()
        mock_model.predict_on_batch.return_value = np.array([[0.7, 0.3]])
        mock_get_model.return_value = mock_model
        mock_info.return_value = _fake_model_info()

        client.post(
            "/api/v1/predict",
            files={"file": ("img.jpg", b"data", "image/jpeg")},
        )
        record = get_predictions(db)[0]
        assert record.image_thumbnail is not None
        assert len(record.image_thumbnail) > 0

    @patch("img_classifier_api.app.model_manager.get_model")
    @patch("img_classifier_api.app.model_manager.get_info")
    @patch("cv2.imencode")
    @patch("cv2.resize")
    @patch("cv2.imdecode")
    def test_no_record_when_save_false(
        self,
        mock_decode: Mock,
        mock_resize: Mock,
        mock_imencode: Mock,
        mock_info: Mock,
        mock_get_model: Mock,
        client: TestClient,
        db: Session,
    ) -> None:
        """save_to_history=false must not persist any record."""
        fake_image = np.zeros((64, 64, 3), dtype=np.uint8)
        mock_decode.return_value = fake_image
        mock_resize.return_value = fake_image
        mock_imencode.return_value = (True, np.zeros(10, dtype=np.uint8))
        mock_model = Mock()
        mock_model.predict_on_batch.return_value = np.array([[0.5, 0.5]])
        mock_get_model.return_value = mock_model
        mock_info.return_value = _fake_model_info()

        response = client.post(
            "/api/v1/predict?save_to_history=false",
            files={"file": ("img.jpg", b"data", "image/jpeg")},
        )
        assert response.status_code == 200
        assert get_predictions(db) == []


# ---------------------------------------------------------------------------
# POST /api/v1/predict/compare
# ---------------------------------------------------------------------------


class TestComparePredict:
    """Tests for the multi-model comparison endpoint."""

    @pytest.fixture
    def plain_client(self) -> TestClient:
        return TestClient(app)

    @pytest.mark.parametrize("repetitions", [1, 100], ids=["duplicate", "repeated-selection"])
    @patch("img_classifier_api.routers.predictions.predict_bytes")
    def test_duplicate_model_preserves_first_result(
        self, mock_run: AsyncMock, plain_client: TestClient, repetitions: int
    ) -> None:
        """A repeated entry must not replace the first prediction after another model fails."""
        result = PredictionResponse(
            class_name="cat", confidence=1.0, probabilities={"cat": 1.0}, model_name="a"
        )
        mock_run.side_effect = [(result, b"image", None), ValueError("bad model"), RuntimeError()]
        response = plain_client.post(
            "/api/v1/predict/compare",
            params={"model_names": ["a", "bad", *(["a"] * repetitions)]},
            files={"file": ("sample.jpg", b"image", "image/jpeg")},
        )
        assert response.status_code == 200
        predictions = response.json()["predictions"]
        assert predictions["a"] == result.model_dump()
        assert predictions["bad"]["class_name"] == "ERROR"
        assert [call.args[2] for call in mock_run.await_args_list] == ["a", "bad"]

    @patch("img_classifier_api.routers.predictions.predict_bytes")
    def test_returns_predictions_for_requested_models(
        self, mock_run: AsyncMock, plain_client: TestClient
    ) -> None:
        mock_run.return_value = (
            PredictionResponse(
                class_name="cat",
                confidence=0.9,
                probabilities={"cat": 0.9, "dog": 0.1},
                model_name="model_a",
            ),
            b"bytes",
            Mock(),
        )

        response = plain_client.post(
            "/api/v1/predict/compare?model_names=model_a",
            files={"file": ("img.jpg", b"data", "image/jpeg")},
        )
        assert response.status_code == 200
        data = response.json()
        assert "model_a" in data["predictions"]
        assert data["predictions"]["model_a"]["class_name"] == "cat"

    @patch("img_classifier_api.routers.predictions.predict_bytes")
    def test_error_in_one_model_returns_error_entry(
        self, mock_run: AsyncMock, plain_client: TestClient
    ) -> None:
        """When a model raises during comparison, the entry has class_name='ERROR'."""
        mock_run.side_effect = Exception("inference failed")

        response = plain_client.post(
            "/api/v1/predict/compare?model_names=bad_model",
            files={"file": ("img.jpg", b"data", "image/jpeg")},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["predictions"]["bad_model"]["class_name"] == "ERROR"
        assert data["predictions"]["bad_model"]["confidence"] == 0.0

    def test_no_models_available_returns_400(self, plain_client: TestClient) -> None:
        """Returns 400 when no models are loaded and no model_names specified."""
        with patch.object(app.state.model_manager, "models", {}):
            response = plain_client.post(
                "/api/v1/predict/compare",
                files={"file": ("img.jpg", b"data", "image/jpeg")},
            )
        assert response.status_code == 400

    @patch("img_classifier_api.routers.predictions.predict_bytes")
    def test_returns_filename_in_response(
        self, mock_run: AsyncMock, plain_client: TestClient
    ) -> None:
        mock_run.return_value = (
            PredictionResponse(
                class_name="dog",
                confidence=0.8,
                probabilities={"dog": 0.8, "cat": 0.2},
                model_name="m",
            ),
            b"b",
            Mock(),
        )
        response = plain_client.post(
            "/api/v1/predict/compare?model_names=m",
            files={"file": ("photo.jpg", b"data", "image/jpeg")},
        )
        assert response.status_code == 200
        assert response.json()["image_name"] == "photo.jpg"


@pytest.mark.parametrize("count", [2, 5], ids=["two-models", "five-models"])
def test_comparison_decodes_once_per_request(count: int) -> None:
    """Reuse pixels within a comparison and resize independently for each model."""
    names = [f"model-{index}" for index in range(count)]
    models = {name: Mock() for name in names}
    infos = {name: _fake_model_info(name) for name in names}
    for index, name in enumerate(names):
        infos[name] = infos[name].model_copy(update={"input_shape": [32 + index, 32 + index, 3]})
        models[name].predict_on_batch.return_value = np.array([[0.25, 0.75]])
    manager = Mock()
    manager.get_model.side_effect = models.__getitem__
    manager.get_info.side_effect = infos.__getitem__
    uploads = [np.full((64, 64, 3), level, np.uint8) for level in (0, 255)]
    with (
        patch.object(app.state, "model_manager", manager),
        patch("cv2.imdecode") as decode,
    ):
        client = TestClient(app)
        for index, pixels in enumerate(uploads):
            decode.return_value = pixels
            response = client.post(
                "/api/v1/predict/compare",
                params={"model_names": names},
                files={"file": ("scan.jpg", b"image", "image/jpeg")},
            )
            assert response.status_code == 200
            predictions = response.json()["predictions"]
            for offset, name in enumerate(names):
                assert predictions[name]["class_name"] == "dog"
                batch = models[name].predict_on_batch.call_args.args[0]
                assert batch.shape == (1, 32 + offset, 32 + offset, 3)
                assert np.all(batch == index)
            assert decode.call_count == index + 1
