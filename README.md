# m4tice-agent-plugins

A multi-plugin monorepo of portable AI agent plugins conforming to the [Agent Plugins Specification v1.1.0](https://agent-plugins.org/specification).

## Using This Marketplace in VS Code

### Prerequisites

- Install [VS Code](https://code.visualstudio.com/) with GitHub Copilot signed in.
- Enable agent plugin support in VS Code Settings:
  ```json
  {
    "chat.plugins.enabled": true
  }
  ```

### Option 1: One-Click Deep Link

Register this repository as a plugin marketplace directly in VS Code:

- [Add Marketplace in VS Code](https://vscode.dev/redirect?url=vscode%3A%2F%2Fchat-plugin%2Fadd-marketplace%3Fref%3Dm4tice%252Fm4tice-agent-plugins)
- [Add Marketplace in VS Code Insiders](https://vscode.dev/redirect?url=vscode-insiders%3A%2F%2Fchat-plugin%2Fadd-marketplace%3Fref%3Dm4tice%252Fm4tice-agent-plugins)

VS Code will prompt you to confirm adding the marketplace. Adding a marketplace makes its plugins discoverable without installing them automatically.

### Option 2: Agent Customizations Editor (UI)

1. Open the Agent Customizations editor via Command Palette (**Chat: Open Customizations**) or the **Open Customizations** button in the Chat view title bar.
2. Select **Browse**, open the source menu, and choose **Configure Marketplaces**.
3. Select **Add Marketplace** and enter:
   ```text
   m4tice/m4tice-agent-plugins
   ```
   *(Full HTTPS URL `https://github.com/m4tice/m4tice-agent-plugins.git`, SSH remote `git@github.com:m4tice/m4tice-agent-plugins.git`, or a `file:///` URI to a local clone also work.)*
4. Return to **Browse**, choose this marketplace from the source menu, and select **Install** on any plugin you want to use.

### Option 3: VS Code `settings.json`

Add this repository to `chat.plugins.marketplaces` in your User or Workspace `settings.json`:

```json
{
  "chat.plugins.enabled": true,
  "chat.plugins.marketplaces": [
    "m4tice/m4tice-agent-plugins"
  ]
}
```

For reproducible installations, append `#<branch|tag|40-char-commit-sha>` (for example, `m4tice/m4tice-agent-plugins#main`).

### Option 4: Chat `/plugin` Command

In a Copilot chat session, register and browse the marketplace using slash commands:

```text
/plugin marketplace add m4tice/m4tice-agent-plugins
/plugin marketplace browse m4tice-agent-plugins
```

### Option 5: Share Marketplace with a Team Workspace

To recommend this marketplace for everyone working in a repository, add it to `.github/copilot/settings.json` (or `.claude/settings.json`):

```json
{
  "extraKnownMarketplaces": {
    "m4tice-agent-plugins": {
      "source": {
        "source": "github",
        "repo": "m4tice/m4tice-agent-plugins"
      }
    }
  }
}
```

### Testing a Local Plugin Directory in VS Code

When developing a plugin from a local clone of this repo, register the plugin folder directly via `chat.pluginLocations` in `settings.json`:

```json
{
  "chat.pluginLocations": {
    "/path/to/m4tice-agent-plugins/m4tice-template": true
  }
}
```

## Repository Structure

Each plugin lives in its own self-contained directory at the repository root (`<plugin-name>/`) and is indexed in `.github/plugin/marketplace.json` (VS Code / Copilot CLI) and `.claude-plugin/marketplace.json` (Claude Code).

```text
m4tice-agent-plugins/
├── .github/
│   ├── plugin/
│   │   └── marketplace.json               # Marketplace catalog for VS Code & Copilot CLI
│   └── workflows/
│       └── validate.yml                   # CI workflow (Ruff, pytest, plugin & catalog validation)
├── .claude-plugin/
│   └── marketplace.json                   # Marketplace catalog for Claude Code (kept in sync)
├── m4tice-template/                       # Reference template plugin (agents, skills, scripts, MCP)
│   ├── plugin.json                        # Required portable manifest (Agent Plugins v1.1.0)
│   ├── mcp.json                           # Portable MCP server definitions
│   ├── README.md
│   ├── scripts/
│   │   └── local_mcp_server.py
│   ├── skills/
│   │   ├── code-review/
│   │   │   ├── SKILL.md
│   │   │   ├── references/checklist.md
│   │   │   └── scripts/check_style.py
│   │   └── scaffold-module/
│   │       ├── SKILL.md
│   │       └── scripts/scaffold.py
│   └── com.github.copilot/
│       └── agents/
│           ├── architect.agent.md
│           └── reviewer.agent.md
├── schemas/
│   └── 1.1.0/                             # Vendored canonical Agent Plugins JSON Schemas
│       ├── plugin.schema.json
│       ├── mcp.schema.json
│       └── hooks.schema.json
├── scripts/
│   └── validate_plugins.py                # Offline schema, SKILL.md, agent, and catalog validator
├── tests/
│   └── test_validate_plugins.py
├── CONTRIBUTING.md
├── LICENSE
└── pyproject.toml
```

## Portable Plugin Layout

Per [Agent Plugins v1.1.0](https://agent-plugins.org/plugin-authors/build-an-agent-plugin), every plugin directory (`<plugin-name>/`) uses fixed component locations:

- `plugin.json` — Required manifest (`$schema`: `https://agent-plugins.org/schemas/1.1.0/plugin.schema.json`)
- `skills/<skill-name>/SKILL.md` — Optional [Agent Skills](https://agent-plugins.org/plugin-authors/skills)
- `mcp.json` — Optional [MCP server configurations](https://agent-plugins.org/plugin-authors/mcp-servers)
- `hooks.json` — Optional [agent lifecycle hooks](https://agent-plugins.org/plugin-authors/hooks)
- `assets/icon.png` — Optional portable icon (lowercase `icon.<ext>` directly inside `assets/`)
- `<reverse.domain.namespace>/` — Optional client-specific [extensions](https://agent-plugins.org/plugin-authors/extensions) (e.g. `com.github.copilot/agents/*.agent.md` for VS Code Copilot custom agents)

## Local Development & Validation

This repository uses [uv](https://docs.astral.sh/uv/) for Python tooling.

```bash
# Install dependencies
uv sync

# Validate all root-level plugins and marketplace catalogs
uv run python scripts/validate_plugins.py

# Run linter and validator tests
uv run ruff check .
uv run pytest
```

## Adding a New Plugin

1. Copy `m4tice-template/` to `<plugin-name>/` at the repository root (lowercase alphanumeric, hyphens, or periods; matching `plugin.json`'s `name`).
2. Update `plugin.json` targeting `https://agent-plugins.org/schemas/1.1.0/plugin.schema.json` and trim any unused components.
3. Register `<plugin-name>` in both `.github/plugin/marketplace.json` and `.claude-plugin/marketplace.json` with `"source": "./<plugin-name>"`.
4. Run `uv run python scripts/validate_plugins.py` to verify conformance.

See [CONTRIBUTING.md](./CONTRIBUTING.md) for detailed authoring guidelines.

## License

[Apache-2.0](./LICENSE)