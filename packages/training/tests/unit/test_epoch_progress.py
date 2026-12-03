"""Epoch progress reaches the caller of a training run, from a real Keras fit down to the API."""

from unittest.mock import Mock, patch

import numpy as np
import pytest

pytest.importorskip("tensorflow", reason="TensorFlow not available")

import tensorflow as tf
from img_classifier_config import BaseConfig

from img_classifier_training import TrainingOrchestrator
from img_classifier_training.callbacks import EpochProgressCallback
from img_classifier_training.trainer import Trainer

pytestmark = pytest.mark.unit

_EPOCHS = 3
_SAMPLES = 16
_FEATURES = 4


def _tiny_fit(callback: EpochProgressCallback) -> None:
    """Fit a one-layer model for a few epochs with a validation split, like a real run."""
    model = tf.keras.Sequential([tf.keras.Input((_FEATURES,)), tf.keras.layers.Dense(2)])
    model.compile(optimizer="sgd", loss="sparse_categorical_crossentropy", metrics=["accuracy"])
    inputs = np.random.default_rng(0).random((_SAMPLES, _FEATURES))
    labels = np.zeros(_SAMPLES, dtype=int)
    model.fit(
        inputs, labels, epochs=_EPOCHS, validation_split=0.25, verbose=0, callbacks=[callback]
    )


def test_callback_reports_every_epoch_with_plain_float_scores() -> None:
    """Keras logs arrive as numpy floats; the callback hands over plain ones, in epoch order."""
    reports: list[tuple[int, dict[str, float]]] = []

    _tiny_fit(EpochProgressCallback(lambda epoch, logs: reports.append((epoch, dict(logs)))))

    assert [epoch for epoch, _ in reports] == list(range(_EPOCHS))
    assert all(type(value) is float for _, logs in reports for value in logs.values())
    assert sorted(reports[0][1]) == ["accuracy", "loss", "val_accuracy", "val_loss"]


def test_callback_tolerates_a_missing_log_dictionary() -> None:
    """Keras may pass no logs; that reports an empty set of scores."""
    reports: list[tuple[int, dict[str, float]]] = []

    EpochProgressCallback(lambda epoch, logs: reports.append((epoch, dict(logs)))).on_epoch_end(
        4, None
    )

    assert reports == [(4, {})]


def _trainer(on_epoch) -> Trainer:
    """A trainer whose other callbacks are all switched off."""
    config = Mock(
        use_early_stopping=False,
        use_model_checkpoint=False,
        use_accuracy_threshold_stopping=False,
    )
    return Trainer(config, Mock(), Mock(), on_epoch=on_epoch)


def test_trainer_adds_the_progress_callback_only_when_asked() -> None:
    """Without a reporter there is no extra callback, so existing runs are unchanged."""
    reporter = Mock()

    with_reporter = _trainer(reporter).get_callbacks()
    without_reporter = _trainer(None).get_callbacks()

    assert ([type(cb) for cb in with_reporter], without_reporter) == ([EpochProgressCallback], [])


def test_single_run_gives_the_reporter_to_the_trainer(tmp_path) -> None:
    """The orchestrator forwards the reporter to the trainer of a single, unoptimised run."""
    reporter = Mock()
    history = {"accuracy": [0.9], "loss": [0.1], "val_accuracy": [0.8], "val_loss": [0.2]}
    with (
        patch("img_classifier_training.orchestrator.ArchitectureFactory"),
        patch("img_classifier_training.orchestrator._DynamicModel"),
        patch("img_classifier_training.orchestrator.Trainer") as trainer_class,
    ):
        trainer_class.return_value.run.return_value = (0.9, 0.1)
        trainer_class.return_value.history.history = history
        orchestrator = TrainingOrchestrator(
            BaseConfig(working_dir=tmp_path), data_loader=Mock(), on_epoch=reporter
        )

        orchestrator._run_single_training()

    assert trainer_class.call_args.kwargs["on_epoch"] is reporter
