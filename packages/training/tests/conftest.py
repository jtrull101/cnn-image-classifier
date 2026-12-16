"""Shared pytest configuration for training package tests."""

import os
import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest


@pytest.fixture(scope="function")
def isolated_tmp_dir(tmp_path_factory, worker_id) -> Iterator[Path]:
    """
    Provide an isolated temporary directory for each test, safe for parallel execution.

    This fixture uses pytest-xdist's worker_id to ensure each worker process
    gets its own isolated directory space.
    """
    if worker_id == "master":
        # Single process - use standard tmp_path
        temp_dir = tmp_path_factory.mktemp("test")
    else:
        # Multiple workers - create worker-specific directories
        root_tmp = tmp_path_factory.getbasetemp().parent
        temp_dir = root_tmp / f"worker_{worker_id}" / f"test_{os.getpid()}"
        temp_dir.mkdir(parents=True, exist_ok=True)

    yield temp_dir

    # Cleanup
    if temp_dir.exists():
        shutil.rmtree(temp_dir, ignore_errors=True)


@pytest.fixture(autouse=True)
def unknown_hardware(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep training tests independent of this machine's free memory; sizing tests inject theirs."""
    monkeypatch.setattr("img_classifier_training.orchestrator.probe_hardware", lambda: None)
