"""Run isolated fault scenarios with guaranteed cleanup and explicit recovery checks."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import dataclass, replace


type Step = Callable[[], None]


@dataclass(frozen=True)
class Trigger:
    """A fault and its inverse, safe to undo even after partial injection."""

    inject: Step
    remediate: Step


@dataclass(frozen=True)
class Scenario:
    """A named, repeatable sequence of injected faults and assertions."""

    name: str
    triggers: tuple[Trigger, ...]
    outage: tuple[Step, ...]
    recovery: tuple[Step, ...]

    def __post_init__(self) -> None:
        """Reject incomplete scenarios before touching a dependency."""
        if not self.name.strip() or not self.triggers or not self.outage or not self.recovery:
            raise ValueError("Provide a name, faults, outage checks and recovery checks")

    def run(self) -> None:
        """Unwind in reverse order even if a trigger or an assertion fails."""
        with ExitStack() as cleanup:
            for trigger in self.triggers:
                cleanup.callback(trigger.remediate)
                trigger.inject()
            for check in self.outage:
                check()
        for check in self.recovery:
            check()


@dataclass(frozen=True)
class ScenarioBuilder:
    """Accumulate triggers and phase-specific assertions without shared mutable state."""

    name: str
    _triggers: tuple[Trigger, ...] = ()
    _outage: tuple[Step, ...] = ()
    _recovery: tuple[Step, ...] = ()

    def trigger(self, fault: Trigger) -> ScenarioBuilder:
        """Append a fault in injection order."""
        return replace(self, _triggers=(*self._triggers, fault))

    def during(self, check: Step) -> ScenarioBuilder:
        """Require an observation while all faults are active."""
        return replace(self, _outage=(*self._outage, check))

    def after(self, check: Step) -> ScenarioBuilder:
        """Require an observation after all faults have been removed."""
        return replace(self, _recovery=(*self._recovery, check))

    def build(self) -> Scenario:
        """Validate the scenario before allowing it to run."""
        return Scenario(self.name, self._triggers, self._outage, self._recovery)
