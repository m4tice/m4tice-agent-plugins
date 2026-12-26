"""Validate Agent Plugins packages against the Agent Plugins v1.1.0 specification."""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

REPO_ROOT = Path(__file__).resolve().parent.parent
SCHEMAS_DIR = REPO_ROOT / "schemas" / "1.1.0"
MARKETPLACE_PATHS = (
    Path(".github/plugin/marketplace.json"),
    Path(".claude-plugin/marketplace.json"),
)
RESERVED_DIRS = frozenset({"schemas", "scripts", "tests", "docs", "dist", "build"})

SKILL_NAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?$")
ICON_FILENAME_RE = re.compile(r"^icon\.[a-z0-9]+$")


@dataclass
class ValidationResult:
    plugin_dir: Path
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def _load_validator(schema_filename: str) -> Draft202012Validator:
    schema_path = SCHEMAS_DIR / schema_filename
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    return Draft202012Validator(schema)


def _is_within_root(path: Path, root: Path) -> bool:
    try:
        resolved_root = root.resolve()
        resolved_path = path.resolve()
        resolved_path.relative_to(resolved_root)
        return True
    except ValueError:
        return False


def _validate_relative_path(
    value: str,
    plugin_root: Path,
    field_label: str,
    errors: list[str],
) -> None:
    if value.startswith("../") or value == "..":
        errors.append(f"{field_label}: path '{value}' escapes plugin root")
        return
    if value.startswith("./"):
        candidate = plugin_root / value
        if not _is_within_root(candidate, plugin_root):
            errors.append(f"{field_label}: path '{value}' resolves outside plugin root")


def _parse_frontmatter(skill_md: Path) -> tuple[dict | None, str | None]:
    text = skill_md.read_text(encoding="utf-8")
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None, "SKILL.md must begin with YAML frontmatter delimited by '---'"

    end_index = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_index = idx
            break

    if end_index is None:
        return None, "SKILL.md YAML frontmatter is missing a closing '---'"

    raw_yaml = "\n".join(lines[1:end_index])
    try:
        data = yaml.safe_load(raw_yaml)
    except yaml.YAMLError as exc:
        return None, f"SKILL.md has invalid YAML frontmatter: {exc}"

    if not isinstance(data, dict):
        return None, "SKILL.md YAML frontmatter must be a mapping"
    return data, None


def _validate_skills(plugin_root: Path, errors: list[str]) -> None:
    skills_dir = plugin_root / "skills"
    if not skills_dir.exists() and not skills_dir.is_symlink():
        return

    if not _is_within_root(skills_dir, plugin_root) or not skills_dir.is_dir():
        errors.append("skills: must resolve to a directory within the plugin root")
        return

    for child in sorted(skills_dir.iterdir()):
        if not child.is_dir():
            continue
        skill_md = child / "SKILL.md"
        if not skill_md.exists():
            errors.append(f"skills/{child.name}: missing SKILL.md")
            continue
        if not _is_within_root(skill_md, plugin_root) or not skill_md.is_file():
            errors.append(
                f"skills/{child.name}/SKILL.md: must resolve to a regular file within plugin root"
            )
            continue

        frontmatter, err = _parse_frontmatter(skill_md)
        if err:
            errors.append(f"skills/{child.name}/SKILL.md: {err}")
            continue

        assert frontmatter is not None
        skill_name = frontmatter.get("name")
        description = frontmatter.get("description")

        if not isinstance(skill_name, str) or not skill_name:
            errors.append(
                f"skills/{child.name}/SKILL.md: frontmatter 'name' must be a non-empty string"
            )
        else:
            if not SKILL_NAME_RE.match(skill_name) or "--" in skill_name:
                errors.append(
                    f"skills/{child.name}/SKILL.md: frontmatter 'name' ({skill_name!r}) "
                    "must be lowercase alphanumeric with single hyphens"
                )
            if skill_name != child.name:
                errors.append(
                    f"skills/{child.name}/SKILL.md: frontmatter 'name' ({skill_name!r}) "
                    f"must match directory name ({child.name!r})"
                )

        if not isinstance(description, str) or not description.strip():
            errors.append(
                f"skills/{child.name}/SKILL.md: "
                "frontmatter 'description' must be a non-empty string"
            )


def _validate_mcp(
    plugin_root: Path,
    validator: Draft202012Validator,
    errors: list[str],
) -> None:
    mcp_path = plugin_root / "mcp.json"
    if not mcp_path.exists() and not mcp_path.is_symlink():
        return

    if not _is_within_root(mcp_path, plugin_root) or not mcp_path.is_file():
        errors.append("mcp.json: must resolve to a regular file within the plugin root")
        return

    try:
        data = json.loads(mcp_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        errors.append(f"mcp.json: invalid JSON ({exc})")
        return

    for err in sorted(validator.iter_errors(data), key=lambda e: list(e.path)):
        loc = ".".join(str(p) for p in err.path) or "<root>"
        errors.append(f"mcp.json ({loc}): {err.message}")

    servers = data.get("mcpServers") if isinstance(data, dict) else None
    if isinstance(servers, dict):
        for server_name, server in servers.items():
            if not isinstance(server, dict) or server.get("type") != "stdio":
                continue
            command = server.get("command")
            if isinstance(command, str):
                _validate_relative_path(
                    command, plugin_root, f"mcp.json mcpServers.{server_name}.command", errors
                )
            cwd = server.get("cwd")
            if isinstance(cwd, str) and cwd.startswith("./"):
                _validate_relative_path(
                    cwd, plugin_root, f"mcp.json mcpServers.{server_name}.cwd", errors
                )


def _validate_hooks(
    plugin_root: Path,
    validator: Draft202012Validator,
    errors: list[str],
) -> None:
    hooks_path = plugin_root / "hooks.json"
    if not hooks_path.exists() and not hooks_path.is_symlink():
        return

    if not _is_within_root(hooks_path, plugin_root) or not hooks_path.is_file():
        errors.append("hooks.json: must resolve to a regular file within the plugin root")
        return

    try:
        data = json.loads(hooks_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        errors.append(f"hooks.json: invalid JSON ({exc})")
        return

    for err in sorted(validator.iter_errors(data), key=lambda e: list(e.path)):
        loc = ".".join(str(p) for p in err.path) or "<root>"
        errors.append(f"hooks.json ({loc}): {err.message}")

    hooks = data.get("hooks") if isinstance(data, dict) else None
    if isinstance(hooks, dict):
        for event_name, handlers in hooks.items():
            if not isinstance(handlers, list):
                continue
            for idx, handler in enumerate(handlers):
                if isinstance(handler, dict) and isinstance(handler.get("command"), str):
                    _validate_relative_path(
                        handler["command"],
                        plugin_root,
                        f"hooks.json hooks.{event_name}[{idx}].command",
                        errors,
                    )


def _validate_assets(plugin_root: Path, errors: list[str]) -> None:
    assets_dir = plugin_root / "assets"
    if not assets_dir.exists() and not assets_dir.is_symlink():
        return

    if not _is_within_root(assets_dir, plugin_root) or not assets_dir.is_dir():
        errors.append("assets: must resolve to a directory within the plugin root")
        return

    for entry in sorted(assets_dir.iterdir()):
        if not entry.is_file() or not ICON_FILENAME_RE.match(entry.name):
            errors.append(
                f"assets/{entry.name}: reserved directory only permits lowercase icon.<ext> files"
            )


def _validate_copilot_agents(plugin_root: Path, errors: list[str]) -> None:
    agents_dir = plugin_root / "com.github.copilot" / "agents"
    if not agents_dir.exists() and not agents_dir.is_symlink():
        return

    if not _is_within_root(agents_dir, plugin_root) or not agents_dir.is_dir():
        errors.append(
            "com.github.copilot/agents: must resolve to a directory within the plugin root"
        )
        return

    for agent_file in sorted(agents_dir.glob("*.agent.md")):
        rel = f"com.github.copilot/agents/{agent_file.name}"
        if not _is_within_root(agent_file, plugin_root) or not agent_file.is_file():
            errors.append(f"{rel}: must resolve to a regular file within the plugin root")
            continue
        frontmatter, err = _parse_frontmatter(agent_file)
        if err:
            errors.append(f"{rel}: {err}")
            continue
        assert frontmatter is not None
        if not isinstance(frontmatter.get("name"), str) or not frontmatter["name"].strip():
            errors.append(f"{rel}: frontmatter 'name' must be a non-empty string")
        if (
            not isinstance(frontmatter.get("description"), str)
            or not frontmatter["description"].strip()
        ):
            errors.append(f"{rel}: frontmatter 'description' must be a non-empty string")


def validate_plugin(
    plugin_root: Path,
    plugin_validator: Draft202012Validator | None = None,
    mcp_validator: Draft202012Validator | None = None,
    hooks_validator: Draft202012Validator | None = None,
) -> ValidationResult:
    plugin_validator = plugin_validator or _load_validator("plugin.schema.json")
    mcp_validator = mcp_validator or _load_validator("mcp.schema.json")
    hooks_validator = hooks_validator or _load_validator("hooks.schema.json")

    result = ValidationResult(plugin_dir=plugin_root)
    manifest_path = plugin_root / "plugin.json"

    if not manifest_path.exists():
        result.errors.append("plugin.json: missing required manifest")
        return result

    if not _is_within_root(manifest_path, plugin_root) or not manifest_path.is_file():
        result.errors.append("plugin.json: must resolve to a regular file within the plugin root")
        return result

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        result.errors.append(f"plugin.json: invalid JSON ({exc})")
        return result

    for err in sorted(plugin_validator.iter_errors(manifest), key=lambda e: list(e.path)):
        loc = ".".join(str(p) for p in err.path) or "<root>"
        result.errors.append(f"plugin.json ({loc}): {err.message}")

    if isinstance(manifest, dict):
        name = manifest.get("name")
        if isinstance(name, str) and name != plugin_root.name:
            result.errors.append(
                f"plugin.json (name): manifest name ({name!r}) "
                f"must match directory name ({plugin_root.name!r})"
            )

    _validate_skills(plugin_root, result.errors)
    _validate_mcp(plugin_root, mcp_validator, result.errors)
    _validate_hooks(plugin_root, hooks_validator, result.errors)
    _validate_assets(plugin_root, result.errors)
    _validate_copilot_agents(plugin_root, result.errors)
    return result


def discover_plugins(repo_root: Path) -> list[Path]:
    if not repo_root.exists():
        return []
    return sorted(
        child
        for child in repo_root.iterdir()
        if child.is_dir()
        and not child.name.startswith(".")
        and child.name not in RESERVED_DIRS
        and (child / "plugin.json").exists()
    )


def validate_marketplaces(repo_root: Path, plugin_dirs: list[Path]) -> list[str]:
    errors: list[str] = []
    parsed_catalogs: list[tuple[Path, dict]] = []

    for rel_path in MARKETPLACE_PATHS:
        catalog_path = repo_root / rel_path
        if not catalog_path.is_file():
            errors.append(f"{rel_path.as_posix()}: missing marketplace catalog")
            continue
        try:
            data = json.loads(catalog_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"{rel_path.as_posix()}: invalid JSON ({exc})")
            continue
        if not isinstance(data, dict):
            errors.append(f"{rel_path.as_posix()}: top-level value must be an object")
            continue
        if not isinstance(data.get("name"), str) or not data["name"].strip():
            errors.append(f"{rel_path.as_posix()}: missing non-empty 'name'")
        if not isinstance(data.get("plugins"), list):
            errors.append(f"{rel_path.as_posix()}: 'plugins' must be a list")
            continue
        parsed_catalogs.append((rel_path, data))

    if len(parsed_catalogs) == 2 and parsed_catalogs[0][1] != parsed_catalogs[1][1]:
        errors.append(
            f"{parsed_catalogs[0][0].as_posix()} and {parsed_catalogs[1][0].as_posix()} "
            "must stay in sync"
        )

    discovered_names = {p.name for p in plugin_dirs}
    for rel_path, data in parsed_catalogs:
        seen_names: set[str] = set()
        for idx, entry in enumerate(data["plugins"]):
            prefix = f"{rel_path.as_posix()} plugins[{idx}]"
            if not isinstance(entry, dict):
                errors.append(f"{prefix}: entry must be an object")
                continue
            name = entry.get("name")
            source = entry.get("source")
            if not isinstance(name, str) or not name:
                errors.append(f"{prefix}: missing non-empty 'name'")
                continue
            if name in seen_names:
                errors.append(f"{prefix}: duplicate plugin name {name!r}")
            seen_names.add(name)

            if isinstance(source, str):
                if not source.startswith("./"):
                    errors.append(f"{prefix}: local source {source!r} must start with './'")
                    continue
                target = repo_root / source
                if not _is_within_root(target, repo_root) or not (target / "plugin.json").is_file():
                    errors.append(
                        f"{prefix}: source {source!r} does not point to a valid plugin directory"
                    )
                    continue
                manifest = json.loads((target / "plugin.json").read_text(encoding="utf-8"))
                if manifest.get("name") != name:
                    errors.append(
                        f"{prefix}: name {name!r} does not match "
                        f"{source}/plugin.json name ({manifest.get('name')!r})"
                    )
                if "version" in entry and "version" in manifest:
                    if entry["version"] != manifest["version"]:
                        errors.append(
                            f"{prefix}: version {entry['version']!r} does not match "
                            f"{source}/plugin.json version ({manifest['version']!r})"
                        )

        missing = sorted(discovered_names - seen_names)
        for missing_name in missing:
            errors.append(
                f"{rel_path.as_posix()}: root plugin {missing_name!r} is not registered"
            )

    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate root-level Agent Plugins packages and marketplace catalogs."
    )
    parser.add_argument(
        "repo_root",
        nargs="?",
        type=Path,
        default=REPO_ROOT,
        help="Repository root containing plugin directories (default: repo root)",
    )
    args = parser.parse_args(argv)

    plugin_dirs = discover_plugins(args.repo_root)
    plugin_validator = _load_validator("plugin.schema.json")
    mcp_validator = _load_validator("mcp.schema.json")
    hooks_validator = _load_validator("hooks.schema.json")

    failed = 0
    for plugin_dir in plugin_dirs:
        res = validate_plugin(plugin_dir, plugin_validator, mcp_validator, hooks_validator)
        if res.ok:
            print(f"[PASS] {plugin_dir.name}")
        else:
            failed += 1
            print(f"[FAIL] {plugin_dir.name}")
            for err in res.errors:
                print(f"  - {err}")

    marketplace_errors = validate_marketplaces(args.repo_root, plugin_dirs)
    if marketplace_errors:
        failed += 1
        print("[FAIL] marketplace catalogs")
        for err in marketplace_errors:
            print(f"  - {err}")
    else:
        print("[PASS] marketplace catalogs")

    passed = len(plugin_dirs) - (failed - (1 if marketplace_errors else 0))
    print(f"\nValidated {len(plugin_dirs)} plugin(s): {passed} passed, {failed} failure group(s).")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
