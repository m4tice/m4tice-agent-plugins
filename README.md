# m4tice-agent-plugins

A multi-plugin monorepo of portable AI agent plugins conforming to the [Agent Plugins Specification v1.1.0](https://agent-plugins.org/specification).

## Repository Structure

Each subdirectory under `plugins/` is an independent, self-contained Agent Plugin that can be copied, distributed, or installed on its own without referencing files outside its plugin root.

```text
m4tice-agent-plugins/
├── plugins/                     # Independent Agent Plugin packages
│   └── hello-world/             # Starter reference plugin
│       ├── plugin.json          # Required portable manifest
│       ├── README.md
│       └── skills/              # Optional Agent Skills
│           └── greet/
│               └── SKILL.md
├── schemas/
│   └── 1.1.0/                   # Vendored canonical Agent Plugins JSON Schemas
│       ├── plugin.schema.json
│       ├── mcp.schema.json
│       └── hooks.schema.json
├── scripts/
│   └── validate_plugins.py      # Offline schema, SKILL.md, and containment validator
├── tests/
│   └── test_validate_plugins.py
├── .github/
│   └── workflows/
│       └── validate.yml         # CI workflow (Ruff, pytest, plugin validation)
├── CONTRIBUTING.md
├── LICENSE
└── pyproject.toml
```

## Portable Plugin Layout

Per [Agent Plugins v1.1.0](https://agent-plugins.org/plugin-authors/build-an-agent-plugin), every plugin under `plugins/<plugin-name>/` uses fixed component locations:

- `plugin.json` — Required manifest (`$schema`: `https://agent-plugins.org/schemas/1.1.0/plugin.schema.json`)
- `skills/<skill-name>/SKILL.md` — Optional [Agent Skills](https://agent-plugins.org/plugin-authors/skills)
- `mcp.json` — Optional [MCP server configurations](https://agent-plugins.org/plugin-authors/mcp-servers)
- `hooks.json` — Optional [agent lifecycle hooks](https://agent-plugins.org/plugin-authors/hooks)
- `assets/icon.png` — Optional portable icon (lowercase `icon.<ext>` directly inside `assets/`)
- `<reverse.domain.namespace>/` — Optional client-specific [extensions](https://agent-plugins.org/plugin-authors/extensions)

## Local Development & Validation

This repository uses [uv](https://docs.astral.sh/uv/) for Python tooling.

```bash
# Install dependencies
uv sync

# Validate all plugins under plugins/
uv run python scripts/validate_plugins.py

# Run linter and validator tests
uv run ruff check .
uv run pytest
```

## Adding a New Plugin

1. Create a new directory `plugins/<plugin-name>/` (lowercase alphanumeric, hyphens, or periods; matching `plugin.json`'s `name`).
2. Add `plugin.json` targeting `https://agent-plugins.org/schemas/1.1.0/plugin.schema.json`.
3. Add optional `skills/`, `mcp.json`, `hooks.json`, or `assets/icon.png` as needed.
4. Run `uv run python scripts/validate_plugins.py` to verify conformance.

See [CONTRIBUTING.md](./CONTRIBUTING.md) for detailed authoring guidelines.

## License

[Apache-2.0](./LICENSE)