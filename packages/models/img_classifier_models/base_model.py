"""Base model interface."""

import logging
from abc import ABC, abstractmethod
from enum import StrEnum
from pathlib import Path

import tensorflow as tf
from img_classifier_config import BaseConfig

logger = logging.getLogger(__name__)

# Where TensorFlow looks for NVIDIA's ptxas, relative to the site-packages that hold it.
_PTXAS = Path("nvidia") / "cuda_nvcc" / "bin" / "ptxas"


def xla_compilation(site_packages: Path | None = None) -> bool:
    """Whether models may use XLA: only when NVIDIA's `ptxas` sits next to TensorFlow.

    Keras turns XLA on by default for GPU training, and XLA's autotuner runs `ptxas`. The published
    GPU image leaves `ptxas` out, because NVIDIA does not list it as redistributable, so XLA stays
    off there. `make cuda-tools` fetches it onto the user's own machine and mounts it; this then
    finds it and turns XLA on. Any other install that has the full CUDA wheels has it too.

    Args:
        site_packages: Folder to look in (default: the one that holds TensorFlow).

    Returns:
        True when `ptxas` is present.
    """
    root = site_packages if site_packages is not None else Path(tf.__file__).resolve().parents[1]
    return (root / _PTXAS).is_file()


class OptimizerName(StrEnum):
    """Supported optimizer name strings."""

    ADAM = "adam"
    SGD = "sgd"
    RMSPROP = "rmsprop"


class BaseModel(ABC):
    """Abstract base class for all models.

    This class defines the interface that all models must implement,
    making it easy to create new model architectures.
    """

    def __init__(self, config: BaseConfig):
        """Initialize the model.

        Args:
            config: Configuration object
        """
        self.config = config
        self.model: tf.keras.Model | None = None

    @abstractmethod
    def build(self) -> tf.keras.Model:
        """Build and return the model architecture.

        Returns:
            Compiled Keras model
        """

    def compile(
        self,
        optimizer: str | tf.keras.optimizers.Optimizer | None = None,
        loss: str | None = None,
        metrics: list[str] | None = None,
        learning_rate: float | None = None,
    ) -> None:
        """Compile the model.

        Args:
            optimizer: Keras optimizer (default: Adam with config learning rate)
            loss: Loss function (default: categorical_crossentropy)
            metrics: List of metrics (default: ['acc'])
            learning_rate: Optional override for optimizer learning rate
        """
        if self.model is None:
            self.model = self.build()

        lr = learning_rate if learning_rate is not None else self.config.learning_rate

        if optimizer is None:
            optimizer_obj = tf.keras.optimizers.Adam(learning_rate=lr)
        elif isinstance(optimizer, str):
            opt_name = optimizer.lower()
            if opt_name == OptimizerName.ADAM:
                optimizer_obj = tf.keras.optimizers.Adam(learning_rate=lr)
            elif opt_name == OptimizerName.SGD:
                optimizer_obj = tf.keras.optimizers.SGD(learning_rate=lr)
            elif opt_name == OptimizerName.RMSPROP:
                optimizer_obj = tf.keras.optimizers.RMSprop(learning_rate=lr)
            else:
                raise ValueError(f"Unsupported optimizer: {optimizer}")
        else:
            optimizer_obj = optimizer

        if loss is None:
            loss = "categorical_crossentropy"

        if metrics is None:
            metrics = ["accuracy"]

        if self.model is None:
            raise RuntimeError("Model must be built before compile")
        self.model.compile(
            optimizer=optimizer_obj, loss=loss, metrics=metrics, jit_compile=xla_compilation()
        )

    def summary(self) -> str:
        """Print and return model summary as a string.

        Returns:
            str: The textual summary of the model.
        """
        if self.model is None:
            self.model = self.build()
        if self.model is None:
            raise RuntimeError("Model build should return a valid model")

        lines = []
        self.model.summary(print_fn=lines.append)
        summary_text = "\n".join(lines)
        logger.info(summary_text)
        return summary_text

    def save(self, filepath: Path) -> None:
        """Save the model.

        Args:
            filepath: Path where model should be saved
        """
        if self.model is None:
            raise ValueError("Model not built yet")

        filepath.parent.mkdir(parents=True, exist_ok=True)
        self.model.save(filepath)
        logger.info("Model saved to %s", filepath)

    def load(self, filepath: Path) -> tf.keras.Model:
        """Load a saved model and attach it to this instance.

        Args:
            filepath: Path to saved model

        Returns:
            Loaded Keras model
        """
        loaded_model = tf.keras.models.load_model(filepath)
        # The file keeps the XLA setting it was compiled with, and this machine may not allow it.
        loaded_model.jit_compile = xla_compilation()
        self.model = loaded_model
        return loaded_model
