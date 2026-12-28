"""Refresh SHA-384 attributes after rebuilding the dashboard's locked scripts."""

import base64
import hashlib
import re
import sys
from pathlib import Path


_SCRIPTS = ("htmx.min.js", "alpine.min.js", "chart.umd.js")


def refresh(assets: Path, template: Path) -> None:
    """Require one matching tag per script before replacing any digest on disk."""
    content = template.read_bytes()
    for name in _SCRIPTS:
        source = re.escape(f'src="/static/ui/{name}"'.encode())
        pattern = rb"(<script\b[^>]*?" + source + rb'\s+integrity="sha384-)[A-Za-z0-9+/]{64}"'
        digest = base64.b64encode(hashlib.sha384((assets / name).read_bytes()).digest())
        content, matches = re.subn(pattern, rb"\g<1>" + digest + b'"', content)
        if matches != 1:
            raise ValueError(f"expected one integrity attribute for {name}, found {matches}")
    template.write_bytes(content)


if __name__ == "__main__":
    refresh(Path(sys.argv[1]), Path(sys.argv[2]))
