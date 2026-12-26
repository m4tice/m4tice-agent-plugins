# m4tice-template

Reference plugin template conforming to the [Agent Plugins Specification v1.1.0](https://agent-plugins.org/specification) with VS Code Copilot extensions (`com.github.copilot/`).

## Layout

```text
m4tice-template/
├── plugin.json                            # Required Agent Plugins v1.1.0 manifest
├── mcp.json                               # Portable MCP server definitions (stdio + streamable-http)
├── README.md
├── scripts/
│   └── local_mcp_server.py                # Plugin-level script / local stdio MCP server template
├── skills/                                # Portable Agent Skills
│   ├── code-review/
│   │   ├── SKILL.md
│   │   ├── references/
│   │   │   └── checklist.md
│   │   └── scripts/
│   │       └── check_style.py
│   └── scaffold-module/
│       ├── SKILL.md
│       └── scripts/
│           └── scaffold.py
└── com.github.copilot/                    # Copilot client-specific extensions
    └── agents/
        ├── architect.agent.md
        └── reviewer.agent.md
```

## Using This Template

1. Copy `m4tice-template/` to `<your-plugin-name>/` at the repository root.
2. Update `plugin.json` (`name`, `displayName`, `description`, `version`, `homepage`, `keywords`).
3. Keep only the components your plugin needs (`skills/`, `mcp.json`, `hooks.json`, `scripts/`, `com.github.copilot/`).
4. Register `<your-plugin-name>` in `.github/plugin/marketplace.json` and `.claude-plugin/marketplace.json`.
5. Run `uv run python scripts/validate_plugins.py` to validate conformance.
