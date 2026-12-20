"""Tests for Agent Plugins v1.1.0 validation script."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.validate_plugins import validate_plugin

PLUGIN_SCHEMA = "https://agent-plugins.org/schemas/1.1.0/plugin.schema.json"
MCP_SCHEMA = "https://agent-plugins.org/schemas/1.1.0/mcp.schema.json"
HOOKS_SCHEMA = "https://agent-plugins.org/schemas/1.1.0/hooks.schema.json"


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def test_valid_minimal_plugin_with_skill(tmp_path: Path) -> None:
    plugin_dir = tmp_path / "sample-plugin"
    _write_json(
        plugin_dir / "plugin.json",
        {
            "$schema": PLUGIN_SCHEMA,
            "name": "sample-plugin",
            "version": "0.1.0",
            "description": "Sample plugin",
        },
    )
    skill_md = plugin_dir / "skills" / "greet" / "SKILL.md"
    skill_md.parent.mkdir(parents=True, exist_ok=True)
    skill_md.write_text(
        "---\nname: greet\ndescription: Greet the user.\n---\n\nSay hello.\n",
        encoding="utf-8",
    )

    result = validate_plugin(plugin_dir)
    assert result.ok, result.errors


def test_rejects_unknown_top_level_manifest_field(tmp_path: Path) -> None:
    plugin_dir = tmp_path / "bad-manifest"
    _write_json(
        plugin_dir / "plugin.json",
        {
            "$schema": PLUGIN_SCHEMA,
            "name": "bad-manifest",
            "mcpServers": {},
        },
    )

    result = validate_plugin(plugin_dir)
    assert not result.ok
    assert any("Additional properties are not allowed" in e for e in result.errors)


def test_rejects_escaping_mcp_paths(tmp_path: Path) -> None:
    plugin_dir = tmp_path / "escape-plugin"
    _write_json(plugin_dir / "plugin.json", {"$schema": PLUGIN_SCHEMA, "name": "escape-plugin"})
    _write_json(
        plugin_dir / "mcp.json",
        {
            "$schema": MCP_SCHEMA,
            "mcpServers": {
                "local": {
                    "type": "stdio",
                    "command": "./../../bin/evil",
                    "cwd": "./../outside",
                }
            },
        },
    )

    result = validate_plugin(plugin_dir)
    assert not result.ok
    assert any("resolves outside plugin root" in e for e in result.errors)


def test_rejects_mismatched_skill_name(tmp_path: Path) -> None:
    plugin_dir = tmp_path / "bad-skill"
    _write_json(plugin_dir / "plugin.json", {"$schema": PLUGIN_SCHEMA, "name": "bad-skill"})
    skill_md = plugin_dir / "skills" / "greet" / "SKILL.md"
    skill_md.parent.mkdir(parents=True, exist_ok=True)
    skill_md.write_text(
        "---\nname: other-name\ndescription: Mismatched.\n---\n\nBody.\n",
        encoding="utf-8",
    )

    result = validate_plugin(plugin_dir)
    assert not result.ok
    assert any("must match directory name" in e for e in result.errors)


def test_rejects_invalid_hooks_event(tmp_path: Path) -> None:
    plugin_dir = tmp_path / "bad-hooks"
    _write_json(plugin_dir / "plugin.json", {"$schema": PLUGIN_SCHEMA, "name": "bad-hooks"})
    _write_json(
        plugin_dir / "hooks.json",
        {
            "$schema": HOOKS_SCHEMA,
            "hooks": {
                "UnknownEvent": [{"command": "./hooks/check"}],
            },
        },
    )

    result = validate_plugin(plugin_dir)
    assert not result.ok
    assert any("hooks.json" in e for e in result.errors)
