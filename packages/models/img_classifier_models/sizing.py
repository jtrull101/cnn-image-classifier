"""Fit the architecture and batch size into the memory that is free.

The estimate covers each weight with its gradient and Adam's two moments, and each image's
activations with their gradients. Measured peaks exceed it by a roughly fixed amount that TensorFlow
takes for itself (up to 1.1 GiB on a GPU, 0.7 GiB on a CPU), so that is reserved first and only part
of the rest is budgeted.
"""

import logging
import math
from dataclasses import dataclass

from img_classifier_config import ArchitectureComplexity, BaseConfig

from img_classifier_models.architecture_generator import ArchitectureFactory, ArchitectureSpec
from img_classifier_models.hardware import Hardware, HardwareKind

logger = logging.getLogger(__name__)

_BYTES_PER_VALUE = 4
_VALUES_PER_WEIGHT = 4
_VALUES_PER_ACTIVATION = 2
_BUDGET_PERCENT = 80
_MIB = 2**20
_RUNTIME_RESERVE_BYTES = {HardwareKind.GPU: 1280 * _MIB, HardwareKind.CPU: 768 * _MIB}
_SMALLEST_PREFERRED_BATCH = 8
_BY_SIZE = (
    ArchitectureComplexity.DEEP,
    ArchitectureComplexity.MEDIUM,
    ArchitectureComplexity.SIMPLE,
)


@dataclass(frozen=True)
class SizingPlan:
    """What to train and whether it is expected to fit."""

    complexity: ArchitectureComplexity
    batch_size: int
    estimated_bytes: int
    budget_bytes: int

    @property
    def fits(self) -> bool:
        """Whether the estimate is within the budget."""
        return self.estimated_bytes <= self.budget_bytes


@dataclass(frozen=True)
class _Counts:
    """Trainable and buffer values of a network, and activation values per image."""

    parameters: int
    activations: int


def _count(spec: ArchitectureSpec, input_shape: tuple[int, ...], num_classes: int) -> _Counts:
    """Walk the layers ``ArchitectureFactory`` builds from ``spec``."""
    height, width, channels = input_shape
    parameters = activations = 0
    for block in spec.conv_blocks:
        filters = block["filters"]
        parameters += (math.prod(block["kernel_size"]) * channels + 1) * filters
        activations += height * width * filters
        if spec.use_batch_norm:
            parameters += 4 * filters
            activations += height * width * filters
        if block.get("pooling", True):
            height, width = height // 2, width // 2
            activations += height * width * filters
        channels = filters
    features = channels if spec.use_global_pooling else height * width * channels
    for units in (*spec.dense_layers, num_classes):
        parameters += (features + 1) * units
        activations += units
        features = units
    return _Counts(parameters, activations)


def parameter_count(spec: ArchitectureSpec, input_shape: tuple[int, ...], num_classes: int) -> int:
    """How many weights the built model has."""
    return _count(spec, input_shape, num_classes).parameters


def estimate_training_bytes(
    spec: ArchitectureSpec, input_shape: tuple[int, ...], num_classes: int, batch_size: int
) -> int:
    """Memory one training step needs."""
    counts = _count(spec, input_shape, num_classes)
    per_image = math.prod(input_shape) + _VALUES_PER_ACTIVATION * counts.activations
    return _BYTES_PER_VALUE * (_VALUES_PER_WEIGHT * counts.parameters + batch_size * per_image)


def _batches(requested: int, smallest: int) -> list[int]:
    """``requested``, halved down to ``smallest`` (never raised above ``requested``)."""
    sizes = [requested]
    while sizes[-1] > smallest:
        sizes.append(max(sizes[-1] // 2, smallest))
    return sizes


def plan_training_size(
    input_shape: tuple[int, ...],
    num_classes: int,
    ceiling: ArchitectureComplexity,
    batch_size: int,
    hardware: Hardware,
    may_shrink_model: bool,
) -> SizingPlan:
    """The largest plan no bigger than ``ceiling`` and ``batch_size`` that fits.

    The batch is halved (to eight at least) before a simpler model is taken, and goes below eight
    only when nothing else fits. When even that does not, the smallest plan is returned with
    ``fits`` false.
    """
    spare = hardware.free_bytes - _RUNTIME_RESERVE_BYTES[hardware.kind]
    budget = max(spare * _BUDGET_PERCENT // 100, 0)
    models = _BY_SIZE[_BY_SIZE.index(ceiling) :] if may_shrink_model else (ceiling,)

    def plan(complexity: ArchitectureComplexity, batch: int) -> SizingPlan:
        spec = ArchitectureFactory.spec_for(complexity)
        needed = estimate_training_bytes(spec, input_shape, num_classes, batch)
        return SizingPlan(complexity, batch, needed, budget)

    preferred = [
        (model, batch)
        for model in models
        for batch in _batches(batch_size, _SMALLEST_PREFERRED_BATCH)
    ]
    last_resort = [(models[-1], batch) for batch in _batches(batch_size, 1)]
    for complexity, batch in preferred + last_resort:
        candidate = plan(complexity, batch)
        if candidate.fits:
            break
    return candidate


def fit_to_hardware(config: BaseConfig, hardware: Hardware | None) -> BaseConfig:
    """A copy of ``config`` whose batch, and ``auto`` architecture, suit the hardware.

    The config itself is returned when it already fits or the hardware is unknown. A chosen
    architecture is never replaced.
    """
    if hardware is None:
        return config
    chosen = ArchitectureComplexity(
        getattr(config, "architecture_complexity", ArchitectureComplexity.AUTO)
    )
    is_auto = chosen is ArchitectureComplexity.AUTO
    ceiling = ArchitectureFactory.auto_select_complexity(config) if is_auto else chosen
    plan = plan_training_size(
        config.input_shape, config.num_classes, ceiling, config.batch_size, hardware, is_auto
    )
    logger.info(
        "Sized for %s with %d bytes free: %s model, batch %d (about %d bytes)",
        hardware.kind,
        hardware.free_bytes,
        plan.complexity,
        plan.batch_size,
        plan.estimated_bytes,
    )
    if not plan.fits:
        logger.warning("Training may run out of memory: no model and batch fit the free memory")
    if plan.complexity is ceiling and plan.batch_size == config.batch_size:
        return config
    return config.model_copy(
        update={"architecture_complexity": plan.complexity, "batch_size": plan.batch_size}
    )
