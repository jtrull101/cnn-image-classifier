"""Sizing the model and batch to the memory that is free."""

import pytest
from img_classifier_config import ArchitectureComplexity, BaseConfig

from img_classifier_models import ArchitectureFactory
from img_classifier_models.hardware import Hardware, HardwareKind
from img_classifier_models.sizing import (
    estimate_training_bytes,
    fit_to_hardware,
    parameter_count,
    plan_training_size,
)

pytestmark = pytest.mark.unit

SIMPLE = ArchitectureComplexity.SIMPLE
MEDIUM = ArchitectureComplexity.MEDIUM
DEEP = ArchitectureComplexity.DEEP
_SHAPE = (128, 128, 3)
_PLENTY = 10**12


def _needs(complexity: ArchitectureComplexity, batch: int) -> int:
    return estimate_training_bytes(ArchitectureFactory.spec_for(complexity), _SHAPE, 4, batch)


_MIB = 2**20
_GPU_RESERVE = 1280 * _MIB
_CPU_RESERVE = 768 * _MIB


def _free_for(needed: int) -> int:
    """The least free GPU memory whose budget holds ``needed`` bytes."""
    return _GPU_RESERVE - (-needed * 5 // 4)


def _gpu(free: int) -> Hardware:
    return Hardware(HardwareKind.GPU, free)


def _plan(free: int, ceiling=DEEP, batch: int = 32, shrink_model: bool = True):
    return plan_training_size(_SHAPE, 4, ceiling, batch, _gpu(free), shrink_model)


@pytest.mark.parametrize("complexity", [SIMPLE, MEDIUM, DEEP])
@pytest.mark.parametrize("shape", [(64, 64, 1), (128, 128, 3), (100, 75, 3)])
def test_the_parameter_count_is_what_keras_builds(complexity, shape) -> None:
    config = BaseConfig(image_size=shape[:2], color_channels=shape[2], num_classes=5)
    model = ArchitectureFactory.create(config, complexity=complexity)
    spec = ArchitectureFactory.spec_for(complexity)
    assert parameter_count(spec, shape, 5) == model.count_params()


def test_a_single_pixel_network_is_counted_byte_for_byte() -> None:
    """One 2x2 grey image through one 1-filter block and no hidden layer."""
    from img_classifier_models.architecture_generator import ArchitectureSpec

    block = {"filters": 1, "kernel_size": (1, 1), "activation": "relu", "pooling": True}
    spec = ArchitectureSpec("tiny", [block], [], dropout_rate=0.0)
    # parameters: conv 1+1, output 1*2+2 = 6. per image: input 4, conv 4, pool 1, output 2.
    assert parameter_count(spec, (2, 2, 1), 2) == 6
    assert estimate_training_bytes(spec, (2, 2, 1), 2, 3) == 4 * (4 * 6 + 3 * (4 + 2 * 7))


@pytest.mark.parametrize("complexity", [SIMPLE, MEDIUM, DEEP])
def test_a_bigger_batch_needs_more_memory(complexity) -> None:
    assert _needs(complexity, 33) > _needs(complexity, 32)


def test_plenty_of_memory_changes_nothing() -> None:
    plan = _plan(_PLENTY)
    assert (plan.complexity, plan.batch_size, plan.fits) == (DEEP, 32, True)


def test_hardware_never_enlarges_what_the_data_warrants() -> None:
    plan = _plan(_PLENTY, ceiling=SIMPLE, batch=8)
    assert (plan.complexity, plan.batch_size) == (SIMPLE, 8)


def test_an_exact_fit_is_accepted() -> None:
    plan = _plan(_free_for(_needs(DEEP, 32)))
    assert (plan.complexity, plan.batch_size) == (DEEP, 32)
    assert plan.estimated_bytes == _needs(DEEP, 32) <= plan.budget_bytes


def test_one_byte_short_halves_the_batch() -> None:
    plan = _plan(_free_for(_needs(DEEP, 32)) - 2)
    assert (plan.complexity, plan.batch_size) == (DEEP, 16)


def test_the_batch_is_halved_down_to_eight_before_the_model_shrinks() -> None:
    plan = _plan(_free_for(_needs(DEEP, 8)))
    assert (plan.complexity, plan.batch_size) == (DEEP, 8)


def test_below_that_the_simpler_model_is_taken_at_the_requested_batch() -> None:
    free = _free_for(_needs(DEEP, 8)) - 2
    plan = _plan(free)
    assert plan.complexity in (MEDIUM, SIMPLE)
    assert plan.fits and plan.estimated_bytes <= plan.budget_bytes


def test_a_chosen_architecture_is_kept_and_only_the_batch_shrinks() -> None:
    plan = _plan(_free_for(_needs(DEEP, 2)), shrink_model=False)
    assert (plan.complexity, plan.batch_size, plan.fits) == (DEEP, 2, True)


def test_the_batch_goes_below_eight_only_when_nothing_else_fits() -> None:
    plan = _plan(_free_for(_needs(SIMPLE, 3)), batch=32)
    assert (plan.complexity, plan.batch_size, plan.fits) == (SIMPLE, 2, True)


def test_a_small_requested_batch_is_not_raised() -> None:
    plan = _plan(_PLENTY, batch=3)
    assert plan.batch_size == 3


def test_when_nothing_fits_the_smallest_is_planned_and_flagged() -> None:
    plan = _plan(0)
    assert (plan.complexity, plan.batch_size, plan.fits) == (SIMPLE, 1, False)


def _config(**overrides) -> BaseConfig:
    values = {"image_size": (128, 128), "num_classes": 4, "batch_size": 32} | overrides
    return BaseConfig(**values)


def test_unknown_hardware_leaves_the_config_alone() -> None:
    config = _config()
    assert fit_to_hardware(config, None) is config


@pytest.mark.parametrize("complexity", [ArchitectureComplexity.AUTO, DEEP])
def test_a_config_that_already_fits_is_returned_as_is(complexity) -> None:
    config = _config(architecture_complexity=complexity)
    assert fit_to_hardware(config, _gpu(_PLENTY)) is config


def test_an_auto_architecture_that_has_to_shrink_is_resolved_in_a_copy() -> None:
    config = _config(architecture_complexity=ArchitectureComplexity.AUTO)
    sized = fit_to_hardware(config, _gpu(0))
    assert sized.model_dump()["architecture_complexity"] == SIMPLE
    assert sized.batch_size == 1
    assert config.model_dump()["architecture_complexity"] == ArchitectureComplexity.AUTO
    assert config.batch_size == 32


def test_a_chosen_architecture_survives_a_tight_budget() -> None:
    config = _config(architecture_complexity=DEEP)
    sized = fit_to_hardware(config, _gpu(_free_for(_needs(DEEP, 4))))
    assert (sized.model_dump()["architecture_complexity"], sized.batch_size) == (DEEP, 4)


def test_a_plan_that_does_not_fit_is_logged(caplog) -> None:
    with caplog.at_level("INFO"):
        fit_to_hardware(_config(), _gpu(0))
    assert caplog.messages == [
        f"Sized for gpu with 0 bytes free: simple model, batch 1 (about {_needs(SIMPLE, 1)} bytes)",
        "Training may run out of memory: no model and batch fit the free memory",
    ]


def test_an_odd_batch_is_halved_to_whole_images() -> None:
    plan = _plan(_free_for(_needs(DEEP, 15)), batch=31)
    assert plan.batch_size == 15
    assert isinstance(plan.batch_size, int)


@pytest.mark.parametrize("free", [10**6, 10**8, 10**9, 5 * 10**9])
@pytest.mark.parametrize("batch", [1, 7, 8, 64, 256])
def test_every_plan_is_within_budget_or_flagged(free: int, batch: int) -> None:
    plan = _plan(free, batch=batch)
    assert 1 <= plan.batch_size <= batch
    assert plan.fits == (plan.estimated_bytes <= plan.budget_bytes)


@pytest.mark.parametrize(
    ("kind", "reserve"), [(HardwareKind.GPU, _GPU_RESERVE), (HardwareKind.CPU, _CPU_RESERVE)]
)
def test_the_budget_is_80_percent_of_what_is_left_after_the_runtime(kind, reserve) -> None:
    plan = plan_training_size(_SHAPE, 4, DEEP, 32, Hardware(kind, reserve + 1001), True)
    assert plan.budget_bytes == 800


def test_less_free_than_the_runtime_needs_is_an_empty_budget() -> None:
    assert _plan(_GPU_RESERVE - 1).budget_bytes == 0


# Peak MiB measured on 2026-12-16: (complexity, image side, batch, on the GPU, on the CPU).
_MEASURED = [
    (SIMPLE, 128, 32, 881, 589),
    (MEDIUM, 128, 32, 1586, 932),
    (DEEP, 128, 32, 1893, 1685),
    (SIMPLE, 224, 64, 2636, 1747),
    (MEDIUM, 224, 64, 3827, 3393),
    (DEEP, 224, 32, 2792, 3736),
    (DEEP, 128, 8, 1320, 693),
]


@pytest.mark.parametrize(("complexity", "side", "batch", "gpu_peak", "cpu_peak"), _MEASURED)
def test_the_reserve_covers_every_measured_peak(
    complexity, side, batch, gpu_peak, cpu_peak
) -> None:
    spec = ArchitectureFactory.spec_for(complexity)
    estimate = estimate_training_bytes(spec, (side, side, 3), 4, batch)
    assert gpu_peak * _MIB <= estimate + _GPU_RESERVE
    assert cpu_peak * _MIB <= estimate + _CPU_RESERVE
