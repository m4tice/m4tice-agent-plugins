"""Example skill-scoped script to scaffold a starter Python module."""

from __future__ import annotations

import sys
from pathlib import Path

TEMPLATE = '''"""Module {name}."""

from __future__ import annotations


def run() -> None:
    """Entry point for {name}."""
    raise NotImplementedError
'''


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("Usage: scaffold.py <module-name> <output-dir>")
        return 1
    module_name, output_dir = argv
    target = Path(output_dir) / f"{module_name}.py"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(TEMPLATE.format(name=module_name), encoding="utf-8")
    print(f"Created {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
