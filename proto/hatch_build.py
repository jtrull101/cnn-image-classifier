"""Compile the classifier schema into the wheel without writing into the source tree."""

from pathlib import Path
from tempfile import TemporaryDirectory
from typing import override

from grpc_tools import protoc
from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class ClassifierBuildHook(BuildHookInterface):
    """Package generated modules and type stubs in standard and editable wheels."""

    @override
    def initialize(self, version: str, build_data: dict[str, dict[str, str]]) -> None:
        """Compile in a private directory and register the resulting package with Hatch."""
        root = Path(self.root)
        sources = sorted((root / "classifier").rglob("*.proto"))
        self.output = TemporaryDirectory()
        target = self.output.name
        result = protoc.main(
            [
                "protoc",
                f"-I{root}",
                f"--python_out={target}",
                f"--pyi_out={target}",
                f"--grpc_python_out={target}",
                *map(str, sources),
            ]
        )
        if result:
            self.output.cleanup()
            raise RuntimeError(f"Classifier schema compilation failed with exit code {result}")
        build_data["force_include"][str(Path(target) / "classifier")] = "classifier"

    @override
    def finalize(
        self, version: str, build_data: dict[str, dict[str, str]], artifact_path: str
    ) -> None:
        """Release generated sources once Hatch has written the wheel."""
        self.output.cleanup()
