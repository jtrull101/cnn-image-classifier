"""Python gRPC clients in this repository connect with a call, never by polling connectivity.

``grpc.channel_ready_future`` and ``Channel.subscribe`` start grpcio's connectivity-polling
thread. Under the stack load test it sat in ``watch_connectivity_state`` holding the GIL while the
callers queued on the channel's lock, freezing every call for 4-8 s (most Docker job runs failed
the 2 s p95 that way; traced in #208).
"""

import ast
from pathlib import Path

import pytest


pytestmark = pytest.mark.unit

_ROOT = Path(__file__).parents[2]
# Names that start grpcio's connectivity-polling thread.
_POLLING_NAMES = frozenset({"channel_ready_future", "subscribe"})


def _python_modules() -> list[Path]:
    """Every Python file in the applications and tests, outside virtual environments."""
    found = [*_ROOT.glob("apps/**/*.py"), *_ROOT.glob("tests/**/*.py")]
    return sorted(path for path in found if ".venv" not in path.parts)


def _grpc_names(tree: ast.Module) -> tuple[set[str], set[str]]:
    """The names ``grpc`` is imported as, and polling functions imported from it by name."""
    modules = {
        alias.asname or alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
        if alias.name == "grpc"
    }
    functions = {
        alias.asname or alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module == "grpc"
        for alias in node.names
        if alias.name in _POLLING_NAMES
    }
    return modules, functions


def _polls(function: ast.expr, modules: set[str], functions: set[str]) -> bool:
    """Whether calling ``function`` starts the connectivity-polling thread."""
    if isinstance(function, ast.Name):
        return function.id in functions
    if not isinstance(function, ast.Attribute) or not isinstance(function.value, ast.Name):
        return False
    owner = function.value.id
    if function.attr == "channel_ready_future":
        return owner in modules
    return function.attr == "subscribe" and "channel" in owner.lower()


def _polling_calls(source: str) -> list[int]:
    """Lines that call ``grpc.channel_ready_future`` or a channel's ``subscribe``."""
    tree = ast.parse(source)
    modules, functions = _grpc_names(tree)
    return [
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and _polls(node.func, modules, functions)
    ]


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        pytest.param("import grpc\ngrpc.channel_ready_future(c)\n", [2], id="ready-future-found"),
        pytest.param("import grpc as g\ng.channel_ready_future(c)\n", [2], id="aliased-found"),
        pytest.param(
            "from grpc import channel_ready_future\nchannel_ready_future(c)\n",
            [2],
            id="imported-name-found",
        ),
        pytest.param("channel.subscribe(callback)\n", [1], id="channel-subscribe-found"),
        pytest.param("import grpc\nstub.GetHealth(request)\n", [], id="warm-up-call-allowed"),
        pytest.param("hub.subscribe('job')\n", [], id="other-subscribe-allowed"),
    ],
)
def test_the_scan_finds_polling_calls(source: str, expected: list[int]) -> None:
    """The scan reports each way of starting the poller, and nothing else."""
    assert _polling_calls(source) == expected


@pytest.mark.parametrize("path", _python_modules(), ids=lambda path: str(path.relative_to(_ROOT)))
def test_no_module_polls_channel_connectivity(path: Path) -> None:
    """No module starts grpcio's connectivity-polling thread."""
    assert _polling_calls(path.read_text(encoding="utf-8")) == []
