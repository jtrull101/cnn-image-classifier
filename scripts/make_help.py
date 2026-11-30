"""Print Makefile targets that carry a ``## description``.

A script rather than awk so that ``make help`` also works under the Windows shell.
"""

import re
import sys
from pathlib import Path


_DOCUMENTED_TARGET = re.compile(r"^([a-zA-Z0-9_-]+):(?!=).*?## (.+)$", re.MULTILINE)


def format_help(makefile_text: str) -> str:
    """Return one aligned ``target  description`` line per documented target, in file order."""
    targets = _DOCUMENTED_TARGET.findall(makefile_text)
    width = max((len(name) for name, _ in targets), default=0)
    return "\n".join(f"  {name:<{width}}  {description}" for name, description in targets)


def main(paths: list[str]) -> None:
    """Print the help for every Makefile in ``paths``."""
    for path in paths:
        print(format_help(Path(path).read_text(encoding="utf-8")))


if __name__ == "__main__":
    main(sys.argv[1:])
