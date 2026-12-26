# Contributing

Guidelines for creating and maintaining plugins in `m4tice-agent-plugins`.

## Authoring a Plugin

Every plugin lives in its own directory at the repository root (`<plugin-name>/`) and must conform to the [Agent Plugins Specification v1.1.0](https://agent-plugins.org/specification). Start by copying `m4tice-template/`.

### Checklist

- **Directory & manifest name**: Keep the directory name identical to `name` in `plugin.json` (`1–64` characters, lowercase `a-z`, `0-9`, `-`, `.`, starting and ending with an alphanumeric character, no `--` or `..`). Avoid reserved infrastructure directory names (`schemas`, `scripts`, `tests`, `docs`, `dist`, `build`).
- **Closed manifest schema**: `plugin.json` must declare `"$schema": "https://agent-plugins.org/schemas/1.1.0/plugin.schema.json"` and only use permitted top-level fields. Put client-specific metadata under `extensions` keyed by a reverse-domain namespace.
- **Fixed component locations**:
  - Skills in `skills/<skill-name>/SKILL.md` with YAML frontmatter (`name` matching `<skill-name>`, and `description`).
  - MCP servers in `mcp.json` (`$schema`: `https://agent-plugins.org/schemas/1.1.0/mcp.schema.json`).
  - Hooks in `hooks.json` (`$schema`: `https://agent-plugins.org/schemas/1.1.0/hooks.schema.json`).
  - Icons in `assets/icon.png` (recommended 512×512 PNG; optional additional formats like `assets/icon.svg`).
  - Copilot custom agents in `com.github.copilot/agents/*.agent.md` with YAML frontmatter (`name` and `description`).
- **Marketplace registration**: Add the plugin entry (with `"source": "./<plugin-name>"`) to both `.github/plugin/marketplace.json` and `.claude-plugin/marketplace.json` and keep them in sync.
- **Package containment**: Never reference files outside the plugin root. All plugin-relative paths in `mcp.json` and `hooks.json` must begin with `./` (or `${PLUGIN_ROOT}` / `${PLUGIN_DATA}` where permitted) and resolve inside the plugin directory.

## Validation

Before committing, run:

```bash
uv run ruff check .
uv run pytest
uv run python scripts/validate_plugins.py
```
