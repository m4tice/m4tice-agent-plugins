# Drive Auditor Plugin

A pure **read-only** Agent Plugin (v1.1.0) providing a skill and Copilot custom agent for auditing a drive or directory's storage occupation, PC/OS relevance, and damage/format safety.

## Structure

```text
drive-auditor/
├── plugin.json
├── README.md
├── com.github.copilot/
│   └── agents/
│       └── drive-auditor.agent.md
└── skills/
    └── drive-storage-audit/
        ├── SKILL.md
        └── scripts/
            └── analyze_drive.py
```

## Requirements

- **Python 3.10+** (standard library only — zero third-party packages, zero virtual environment required).
- **No Administrator elevation required** (reports `Access Denied` paths transparently as risk signals).

## Safety & Privacy Guarantees

- **Zero write operations:** Never creates, modifies, moves, deletes, or formats any file or directory.
- **Zero content reads:** Never opens or reads file contents; uses filesystem metadata (`os.scandir`, `shutil.disk_usage`, path heuristics, and OS environment signals) only.
- **Zero network / subprocess execution:** The bundled script is strictly stdlib-only and AST-verified in CI.
- **Privacy note:** Metadata returned to the agent includes directory names, file extensions, `%USERPROFILE%`, `PATH` entries, and `.git` repo locations. Avoid auditing drives with sensitive folder names if you do not want those path names sent to your LLM provider.

## Testing

Unit tests and AST read-only guards live in the repository's root `tests/test_drive_auditor.py` and run automatically in CI:

```bash
uv run pytest tests/test_drive_auditor.py -v
```
