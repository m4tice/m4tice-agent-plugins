from __future__ import annotations

import ast
import builtins
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT_PATH = (
    Path(__file__).resolve().parents[1]
    / "drive-auditor"
    / "skills"
    / "drive-storage-audit"
    / "scripts"
    / "analyze_drive.py"
)


def _load_script_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("analyze_drive", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _write_sized_file(path: Path, size: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x00" * size)


def test_script_is_stdlib_only_and_has_zero_write_or_file_open_calls() -> None:
    """AST guard: analyze_drive.py must stay stdlib-only and 100% pure read-only."""
    tree = ast.parse(SCRIPT_PATH.read_text(encoding="utf-8"))

    forbidden_calls = {
        "open",
        "read_text",
        "read_bytes",
        "write_text",
        "write_bytes",
        "mkdir",
        "makedirs",
        "unlink",
        "remove",
        "rmdir",
        "rename",
        "replace",
        "rmtree",
        "move",
        "copy",
        "copy2",
        "copyfile",
        "copytree",
        "mkstemp",
        "system",
        "popen",
        "eval",
        "exec",
    }
    forbidden_imports = {"subprocess", "socket", "urllib", "http", "ftplib", "smtplib"}
    found_forbidden: list[str] = []
    imported_roots: set[str] = set()

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported_roots.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported_roots.add(node.module.split(".")[0])
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in forbidden_calls:
                found_forbidden.append(node.func.id)
            elif isinstance(node.func, ast.Attribute) and node.func.attr in forbidden_calls:
                found_forbidden.append(node.func.attr)

    assert found_forbidden == [], f"Forbidden write/open/exec calls found: {found_forbidden}"
    assert not (imported_roots & forbidden_imports), (
        f"Forbidden network/subprocess imports found: {imported_roots & forbidden_imports}"
    )
    assert imported_roots <= (sys.stdlib_module_names | {"__future__"})


def test_analyze_path_classifies_risks_and_never_opens_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = _load_script_module()

    root = tmp_path / "SampleDrive"
    _write_sized_file(root / "Photos" / "trip.heic", 4000)
    _write_sized_file(root / "Work" / ".git" / "HEAD", 50)
    _write_sized_file(root / "Work" / "report.pdf", 2000)
    _write_sized_file(root / "SteamLibrary" / "game.pak", 8000)
    _write_sized_file(root / "Temp" / "scratch.tmp", 1000)
    _write_sized_file(root / "Misc" / "blob.xyz", 500)

    def _forbid_open(*args, **kwargs):  # pragma: no cover
        raise AssertionError("analyze_path must never open any file!")

    monkeypatch.setattr(builtins, "open", _forbid_open)

    result = mod.analyze_path(root, max_depth=2)
    assert result.total_files == 6
    assert result.scanned_bytes == 15550
    assert result.git_repo_count == 1
    assert result.risk_bytes["high_value_personal"] == 6000
    assert result.risk_bytes["reinstallable"] == 8000
    assert result.risk_bytes["ephemeral"] == 1000
    assert result.risk_bytes["other"] == 550
    assert result.verdict == "BACKUP REQUIRED"

    child_names = [c.name for c in result.root_tree.children]
    assert child_names[0] == "SteamLibrary"
    assert child_names[1] == "Photos"
    assert child_names[2] == "Work"


def test_system_critical_and_likely_safe_verdicts(tmp_path: Path) -> None:
    mod = _load_script_module()

    sys_dir = tmp_path / "FakeSys"
    _write_sized_file(sys_dir / "Windows" / "System32" / "kernel.dll", 3000)
    sys_res = mod.analyze_path(sys_dir)
    assert sys_res.verdict == "DO NOT FORMAT"
    assert sys_res.risk_bytes["system_critical"] == 3000

    safe_dir = tmp_path / "CacheOnly"
    _write_sized_file(safe_dir / "Temp" / "a.tmp", 1200)
    _write_sized_file(safe_dir / "node_modules" / "pkg" / "index.js", 2400)
    _write_sized_file(safe_dir / ".venv" / "Lib" / "site-packages" / "windows" / "helper.py", 1600)
    safe_res = mod.analyze_path(safe_dir)
    assert safe_res.verdict == "LIKELY SAFE"
    assert safe_res.risk_bytes["system_critical"] == 0
    assert safe_res.risk_bytes["ephemeral"] == 1200
    assert safe_res.risk_bytes["reinstallable"] == 4000


def test_cli_json_and_unicode_text_output(tmp_path: Path) -> None:
    target = tmp_path / "PortableDrive"
    _write_sized_file(target / "Ta\u0300i li\u00ea\u0323u" / "report.pdf", 2048)

    proc_json = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), str(target), "--json", "--depth", "2"],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    payload = json.loads(proc_json.stdout)
    assert payload["mode"] == "read_only_metadata"
    assert payload["verdict"] == "BACKUP REQUIRED"
    assert payload["volume"]["scanned_bytes"] == 2048

    proc_text = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), str(target), "--depth", "2"],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    assert "BACKUP REQUIRED" in proc_text.stdout


def test_high_value_files_in_user_temp_or_top_build_not_masked(tmp_path: Path) -> None:
    mod = _load_script_module()

    root = tmp_path / "UserDrive"
    _write_sized_file(root / "Temp" / "Taxes2026.pdf", 4096)
    _write_sized_file(root / "Build" / "model.blend", 8192)
    res = mod.analyze_path(root)
    assert res.verdict == "BACKUP REQUIRED"
    assert res.risk_bytes["high_value_personal"] == 4096 + 8192


def test_large_unclassified_data_triggers_caution_not_likely_safe(tmp_path: Path) -> None:
    mod = _load_script_module()

    root = tmp_path / "OpaqueDrive"
    _write_sized_file(root / "VMImages" / "disk.qcow2", 2 * 1024 * 1024)
    res = mod.analyze_path(root)
    assert res.verdict == "CAUTION (UNCLASSIFIED DATA)"
    assert any("unclassified" in r.lower() for r in res.verdict_reasons)
