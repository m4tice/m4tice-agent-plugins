"""Minimal stdio MCP server template (replace with your real MCP server implementation)."""

from __future__ import annotations

import json
import sys


def main() -> int:
    """Placeholder JSON-RPC stdio loop for template demonstration."""
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except json.JSONDecodeError:
            continue
        response = {
            "jsonrpc": "2.0",
            "id": request.get("id"),
            "result": {"status": "template-ready"},
        }
        sys.stdout.write(json.dumps(response) + "\n")
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
