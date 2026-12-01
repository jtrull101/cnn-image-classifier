"""Training history plots built with the real pandas, seaborn and matplotlib."""

from pathlib import Path
from types import SimpleNamespace

import matplotlib.pyplot as plt
import pytest

from img_classifier_training.trainer import Trainer


pytestmark = pytest.mark.integration

_HISTORY = {
    "loss": [0.9, 0.5],
    "accuracy": [0.6, 0.8],
    "val_loss": [1.0, 0.7],
    "val_accuracy": [0.5, 0.75],
}


def test_plot_history_draws_every_metric(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Each panel draws the training and validation values of its own metric."""
    drawn: dict[str, list[list[float]]] = {}

    def capture_instead_of_showing() -> None:
        for axis in plt.gcf().axes:
            drawn[axis.get_title()] = sorted(
                [float(value) for value in line.get_ydata()]
                for line in axis.get_lines()
                if len(line.get_ydata())
            )
        plt.close()

    monkeypatch.setattr(plt, "show", capture_instead_of_showing)
    trainer = Trainer.__new__(Trainer)
    trainer.history = SimpleNamespace(history=_HISTORY)
    save_path = tmp_path / "history.png"

    trainer.plot_history(save_path=save_path)

    assert save_path.stat().st_size > 0
    assert drawn == {
        "Loss Plot": [[0.9, 0.5], [1.0, 0.7]],
        "Accuracy Plot": [[0.5, 0.75], [0.6, 0.8]],
    }
