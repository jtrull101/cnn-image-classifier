"""Custom callbacks for model training."""

import logging
from collections.abc import Callable, Mapping

import tensorflow as tf

logger = logging.getLogger(__name__)


class AccuracyThresholdCallback(tf.keras.callbacks.Callback):
    """Stop training when accuracy threshold is reached.

    This callback helps prevent overfitting by stopping training
    when the model achieves very high accuracy on the training set.
    """

    def __init__(self, threshold: float = 0.995):
        """Initialize the callback.

        Args:
            threshold: Accuracy threshold to stop at
        """
        super().__init__()
        self.threshold = threshold

    def on_epoch_end(self, epoch, logs=None) -> None:
        """Check accuracy at the end of each epoch.

        Args:
            epoch: Current epoch number
            logs: Dictionary of metrics
        """
        if logs is None:
            return

        acc = logs.get("accuracy", 0)
        val_acc = logs.get("val_accuracy", 0)

        if acc >= self.threshold or val_acc >= self.threshold:
            logger.info(
                "Reached %.1f%% accuracy. Stopping training to prevent overfitting.",
                self.threshold * 100,
            )
            self.model.stop_training = True


class EpochProgressCallback(tf.keras.callbacks.Callback):
    """Report each finished epoch to a function, so a caller can follow a run as it happens.

    The function runs on Keras's training thread, so it must hand the report over to wherever
    it is needed instead of touching shared state.
    """

    def __init__(self, on_epoch: Callable[[int, Mapping[str, float]], None]):
        """Initialize the callback.

        Args:
            on_epoch: Called with the 0-based epoch number and that epoch's scores
        """
        super().__init__()
        self._on_epoch = on_epoch

    def on_epoch_end(self, epoch, logs=None) -> None:
        """Pass the epoch and its scores, as plain floats, to the reporter.

        Args:
            epoch: Epoch that just finished, counted from 0
            logs: Scores Keras computed for the epoch
        """
        self._on_epoch(epoch, {name: float(value) for name, value in (logs or {}).items()})
