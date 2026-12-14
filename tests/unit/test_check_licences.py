"""The licence gate fails any dependency whose licence is not allowed, unless it is named."""

import pytest
from scripts.check_licences import (
    ALLOWED_BY_NAME,
    LicenceInfo,
    check,
    is_allowed,
    locked_packages,
)


pytestmark = pytest.mark.unit


def _info(
    expression: str | None = None, licence: str | None = None, *classifiers: str
) -> LicenceInfo:
    """Licence metadata as PyPI reports it."""
    return LicenceInfo(expression=expression, licence=licence, classifiers=tuple(classifiers))


@pytest.mark.parametrize(
    ("info", "allowed"),
    [
        pytest.param(_info("MIT"), True, id="expression-mit"),
        pytest.param(_info("Apache-2.0 OR BSD-3-Clause"), True, id="or-both-allowed"),
        pytest.param(
            _info("BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0"), True, id="and-all"
        ),
        pytest.param(_info("MIT OR GPL-3.0-only"), True, id="or-one-allowed"),
        pytest.param(_info("MIT AND GPL-3.0-only"), False, id="and-one-forbidden"),
        pytest.param(_info("GPL-3.0-or-later"), False, id="gpl"),
        pytest.param(_info("AGPL-3.0-only"), False, id="agpl"),
        pytest.param(_info("LicenseRef-NVIDIA-Proprietary"), False, id="proprietary"),
        pytest.param(
            _info("(MIT OR Apache-2.0) AND BSD-3-Clause"), False, id="parentheses-fail-closed"
        ),
        pytest.param(_info("MIT WITH Classpath-exception-2.0"), False, id="exception-fail-closed"),
        pytest.param(_info(None, None, "MIT License"), True, id="classifier-mit"),
        pytest.param(_info(None, None, "BSD License"), True, id="classifier-bsd"),
        pytest.param(_info(None, None, "Apache Software License"), True, id="classifier-apache"),
        pytest.param(
            _info(None, None, "Mozilla Public License 2.0 (MPL 2.0)"), True, id="classifier-mpl"
        ),
        pytest.param(
            _info(None, None, "Python Software Foundation License"), True, id="classifier-psf"
        ),
        pytest.param(
            _info(None, None, "GNU General Public License (GPL)", "Artistic License"),
            False,
            id="classifiers-gpl-and-artistic",
        ),
        pytest.param(
            _info(None, None, "Apache Software License", "GNU General Public License v3 (GPLv3)"),
            True,
            id="dual-classifiers-any-allowed",
        ),
        pytest.param(_info(None, "MPL-2.0 AND MIT"), True, id="legacy-field-expression"),
        pytest.param(_info(None, "3-Clause BSD License"), True, id="legacy-field-alias"),
        pytest.param(_info(None, "Apache License 2.0"), True, id="legacy-field-apache-alias"),
        pytest.param(
            _info(None, "Copyright (c) 2013, Someone. All rights reserved."),
            False,
            id="legacy-field-prose",
        ),
        pytest.param(
            _info(None, "NVIDIA Proprietary Software", "Other/Proprietary License"),
            False,
            id="nvidia",
        ),
        pytest.param(_info(), False, id="nothing-declared"),
    ],
)
def test_a_licence_is_allowed_only_when_the_metadata_says_so(
    info: LicenceInfo, allowed: bool
) -> None:
    """Dual-licensed packages pass if any option is allowed; anything unclear fails."""
    assert is_allowed(info) is allowed


def test_locked_packages_reads_pinned_names_and_versions() -> None:
    """The set to check is exactly what `uv export` pins."""
    requirements = (
        "# comment\n"
        "numpy==2.0.0 \\\n"
        "    --hash=sha256:abc\n"
        "Some_Package==1.2.3 ; python_version >= '3.12'\n"
        "\n"
    )

    assert locked_packages(requirements) == {"numpy": "2.0.0", "some-package": "1.2.3"}


def _fetch(table: dict[str, LicenceInfo]):
    """A fetcher that answers from a table, so no test touches the network."""
    return lambda name, _version: table[name]


def test_every_failure_is_reported_with_its_licence() -> None:
    """The report names each offender, so the fix is obvious."""
    table = {"good": _info("MIT"), "bad": _info("GPL-3.0-only"), "unclear": _info()}

    failures = check({"good": "1", "bad": "2", "unclear": "3"}, _fetch(table), {})

    assert sorted(f.name for f in failures) == ["bad", "unclear"]
    assert next(f for f in failures if f.name == "bad").detail == "GPL-3.0-only"


def test_a_package_allowed_by_name_passes_whatever_its_licence() -> None:
    """Named exceptions are the only way past an unlisted licence, and each carries a reason."""
    table = {"odd": _info("GPL-3.0-only")}

    assert check({"odd": "1"}, _fetch(table), {"odd": "reviewed: reason"}) == []


def test_an_exception_for_a_package_that_is_gone_fails() -> None:
    """A stale exception would silently allow the package if it came back."""
    failures = check({"good": "1"}, _fetch({"good": _info("MIT")}), {"gone": "was needed once"})

    assert [(f.name, f.detail) for f in failures] == [("gone", "exception no longer needed")]


def test_an_exception_for_a_package_that_now_passes_fails() -> None:
    """Once the licence is allowed anyway, the exception is dead weight."""
    failures = check({"fine": "1"}, _fetch({"fine": _info("MIT")}), {"fine": "old reason"})

    assert [(f.name, f.detail) for f in failures] == [("fine", "exception no longer needed")]


@pytest.mark.parametrize("name", ["text-unidecode", "namex", "wrapt"])
def test_the_reviewed_exceptions_are_named_with_reasons(name: str) -> None:
    """The three the owner reviewed stay named, each with a reason."""
    assert ALLOWED_BY_NAME[name]


def test_the_nvidia_runtime_packages_are_named_and_point_at_the_adr() -> None:
    """NVIDIA's libraries are proprietary by design: ADR 12 is why they are allowed."""
    nvidia = {name for name in ALLOWED_BY_NAME if name.startswith("nvidia-")}

    assert {"nvidia-cudnn-cu12", "nvidia-cublas-cu12", "nvidia-cuda-nvcc-cu12"} <= nvidia
    assert all("ADR 12" in ALLOWED_BY_NAME[name] for name in nvidia)
