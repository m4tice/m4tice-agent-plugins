"""Example skill-scoped helper script that scans files for TODO/FIXME markers."""

from __future__ import annotations

import sys
from pathlib import Path


def scan_file(path: Path) -> list[str]:
    findings: list[str] = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if "TODO" in line or "FIXME" in line:
            findings.append(f"{path}:{lineno}: {line.strip()}")
    return findings


def main(argv: list[str]) -> int:
    if not argv:
        print("Usage: check_style.py <file> [<file> ...]")
        return 1
    for arg in argv:
        for finding in scan_file(Path(arg)):
            print(finding)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
