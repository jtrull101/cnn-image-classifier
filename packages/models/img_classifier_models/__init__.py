"""Neural network models package for image classification."""

from img_classifier_models.architecture_generator import (
    ArchitectureComplexity,
    ArchitectureFactory,
    ArchitectureSpec,
    ModelScaler,
    create_architecture_from_config,
)
from img_classifier_models.base_model import XLA_COMPILATION, BaseModel
from img_classifier_models.cnn_classifier import CnnClassifier, SimpleCnn

__all__ = [
    "XLA_COMPILATION",
    "ArchitectureComplexity",
    "ArchitectureFactory",
    "ArchitectureSpec",
    "BaseModel",
    "CnnClassifier",
    "ModelScaler",
    "SimpleCnn",
    "create_architecture_from_config",
]
__version__ = "0.1.0"
