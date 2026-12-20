"""Contract checks for isolated fault injection."""

from collections.abc import Callable

import pytest

from tests.chaos import ScenarioBuilder, Trigger


pytestmark = pytest.mark.unit


@pytest.mark.parametrize("missing", ["name", "trigger", "during", "after"])
def test_missing_steps_rejected(missing: str) -> None:
    """An incomplete scenario must fail at build time without injecting faults."""

    def unexpected() -> None:
        """No fault or validation can run during construction."""
        pytest.fail("Executed an incomplete scenario")

    builder = ScenarioBuilder(" " if missing == "name" else "complete")
    if missing != "trigger":
        builder = builder.trigger(Trigger(unexpected, unexpected))
    if missing != "during":
        builder = builder.during(unexpected)
    if missing != "after":
        builder = builder.after(unexpected)
    with pytest.raises(ValueError, match="Provide a name"):
        builder.build()


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        pytest.param(None, "AB12ba34", id="two-checks-per-phase"),
        pytest.param("B", "ABba", id="partial-injection"),
        pytest.param("2", "AB12ba", id="failed-outage-check"),
        pytest.param("b", "AB12ba", id="failed-remediation"),
        pytest.param("4", "AB12ba34", id="failed-recovery-check"),
    ],
)
def test_cleanup_order(failure: str | None, expected: str) -> None:
    """All attempted triggers unwind, and a failed validation fails the scenario."""
    trace: list[str] = []

    def step(label: str) -> Callable[[], None]:
        """Return one independently observable action."""

        def record() -> None:
            """Fail at the selected action after recording its execution."""
            trace.append(label)
            if label == failure:
                raise RuntimeError(label)

        return record

    scenario = (
        ScenarioBuilder("two faults")
        .trigger(Trigger(step("A"), step("a")))
        .trigger(Trigger(step("B"), step("b")))
        .during(step("1"))
        .during(step("2"))
        .after(step("3"))
        .after(step("4"))
        .build()
    )
    if failure:
        with pytest.raises(RuntimeError, match=failure):
            scenario.run()
    else:
        scenario.run()
    assert "".join(trace) == expected
