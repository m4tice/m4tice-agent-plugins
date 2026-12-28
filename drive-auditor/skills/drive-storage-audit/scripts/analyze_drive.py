#!/usr/bin/env python3
"""Standalone pure read-only Windows/cross-platform drive storage analyzer.

Uses Python standard library only. Inspects filesystem metadata via os.scandir()
without ever opening file contents or performing any write operations.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
import sys
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# Risk tiers ordered from highest to lowest format/damage severity.
RISK_TIERS = (
    "system_critical",
    "high_value_personal",
    "reinstallable",
    "ephemeral",
    "other",
)

SYSTEM_CRITICAL_DIRS = frozenset(
    {
        "windows",
        "boot",
        "efi",
        "programdata",
        "recovery",
        "perflogs",
        "msocache",
        "windowsapps",
        "system volume information",
        "appdata",
        "config.msi",
        "$windows.~bt",
        "$windows.~ws",
    }
)

SYSTEM_CRITICAL_ROOT_FILES = frozenset(
    {
        "pagefile.sys",
        "hiberfil.sys",
        "swapfile.sys",
        "bootmgr",
        "bootnxt",
        "ntldr",
        "boot.ini",
        "dumpstack.log.tmp",
    }
)

EPHEMERAL_DIRS = frozenset(
    {
        "$recycle.bin",
        "recycle.bin",
        "recycled",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        "softwaredistribution",
        "crashdumps",
        "shadercache",
        "dxcache",
        "gpucache",
        "code cache",
        "inetcache",
    }
)

SOFT_EPHEMERAL_DIRS = frozenset({"temp", "tmp", "cache", "caches"})

PROJECT_BUILD_DIRS = frozenset({"dist", "build", "target"})

REINSTALLABLE_DIRS = frozenset(
    {
        "program files",
        "program files (x86)",
        "steamlibrary",
        "steamapps",
        "epic games",
        "riot games",
        "xboxgames",
        "gog galaxy",
        "origin games",
        "ubisoft game launcher",
        "ea games",
        "node_modules",
        ".venv",
        "venv",
        ".conda",
        "anaconda3",
        "miniconda3",
        "site-packages",
        ".cargo",
        ".rustup",
        ".gradle",
        ".m2",
        ".nuget",
    }
)

HIGH_VALUE_EXTS = frozenset(
    {
        # Photos & graphics
        ".jpg", ".jpeg", ".png", ".heic", ".heif", ".dng", ".raw", ".cr2", ".cr3",
        ".nef", ".arw", ".orf", ".rw2", ".tif", ".tiff", ".bmp", ".webp", ".gif",
        ".psd", ".ai", ".svg", ".indd", ".xcf",
        # Video & audio
        ".mp4", ".mov", ".mkv", ".avi", ".wmv", ".m4v", ".3gp", ".mts", ".m2ts",
        ".mp3", ".flac", ".wav", ".m4a", ".aac", ".ogg", ".wma",
        # Documents & office
        ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".odt", ".ods",
        ".odp", ".rtf", ".txt", ".md", ".csv", ".epub", ".one", ".onetoc2",
        # Archives & disk/VM images
        ".zip", ".7z", ".rar", ".tar", ".gz", ".bz2", ".xz", ".zst",
        ".vhdx", ".vhd", ".vmdk", ".ova", ".ovf",
        # Databases, keys, credentials & source code
        ".sqlite", ".sqlite3", ".db", ".accdb", ".mdb", ".kdbx", ".pem", ".key",
        ".pfx", ".p12", ".ppk", ".jks", ".env", ".py", ".js", ".ts", ".tsx",
        ".jsx", ".java", ".c", ".cpp", ".h", ".hpp", ".cs", ".go", ".rs", ".sql",
        ".json", ".yaml", ".yml", ".toml", ".xml", ".ipynb", ".blend", ".dwg",
    }
)

REINSTALLABLE_EXTS = frozenset(
    {
        ".exe", ".msi", ".msix", ".appx", ".iso", ".img", ".cab", ".whl",
        ".nupkg", ".deb", ".rpm", ".dmg", ".pkg", ".dll", ".sys", ".ocx",
        ".pak", ".vpk", ".bsa",
    }
)

EPHEMERAL_EXTS = frozenset(
    {
        ".tmp", ".temp", ".log", ".dmp", ".cache", ".bak", ".old",
        ".crdownload", ".part",
    }
)

ENV_KEYS_TO_CHECK = (
    "SystemDrive",
    "WINDIR",
    "USERPROFILE",
    "APPDATA",
    "LOCALAPPDATA",
    "TEMP",
    "TMP",
    "ProgramFiles",
    "ProgramFiles(x86)",
    "ProgramData",
)


def to_fs_path(path: Path | str) -> str:
    """Return a filesystem path string using Windows extended-length prefix when needed."""
    raw = os.path.abspath(os.fspath(path))
    if os.name == "nt" and not raw.startswith("\\\\?\\") and len(raw) >= 240:
        if raw.startswith("\\\\"):
            return "\\\\?\\UNC\\" + raw[2:]
        return "\\\\?\\" + raw
    return raw


@dataclass
class DirStats:
    """Aggregated metadata for a single directory node (pure read-only)."""

    path: str
    name: str
    depth: int
    total_bytes: int = 0
    file_count: int = 0
    dir_count: int = 0
    access_denied_count: int = 0
    git_repo_count: int = 0
    risk_bytes: dict[str, int] = field(default_factory=lambda: {k: 0 for k in RISK_TIERS})
    children: list[DirStats] = field(default_factory=list)

    @property
    def primary_risk(self) -> str:
        """Return the highest-impact risk tier present in this directory."""
        if self.risk_bytes.get("system_critical", 0) > 0:
            return "system_critical"
        if self.risk_bytes.get("high_value_personal", 0) > 0 or self.git_repo_count > 0:
            return "high_value_personal"
        if self.risk_bytes.get("reinstallable", 0) > 0:
            return "reinstallable"
        if self.risk_bytes.get("ephemeral", 0) > 0:
            return "ephemeral"
        if self.access_denied_count > 0 and self.total_bytes == 0:
            return "access_denied"
        return "other"


@dataclass
class DriveAnalysisResult:
    """Complete pure read-only drive/folder occupancy and safety analysis."""

    target_path: str
    is_drive_root: bool
    elapsed_seconds: float
    volume_total_bytes: int
    volume_used_bytes: int
    volume_free_bytes: int
    scanned_bytes: int
    unaccounted_bytes: int
    total_files: int
    total_dirs: int
    skipped_links: int
    access_denied_count: int
    access_denied_samples: list[str]
    git_repo_count: int
    git_repo_samples: list[str]
    pc_relevance_signals: list[str]
    risk_bytes: dict[str, int]
    risk_file_counts: dict[str, int]
    top_extensions: list[tuple[str, int, int]]
    root_tree: DirStats
    verdict: str
    verdict_reasons: list[str]


def format_bytes(num_bytes: int) -> str:
    """Format byte count into a human-readable IEC unit string."""
    value = float(max(0, num_bytes))
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if value < 1024.0 or unit == "TiB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.2f} {unit}"
        value /= 1024.0
    return f"{value:.2f} TiB"


def _is_drive_root(path: Path) -> bool:
    """Return True if path is a filesystem root (e.g. C:\\, F:\\, /)."""
    resolved = path.resolve()
    return resolved == resolved.parent


def _classify_folder_context(
    folder_name_lower: str,
    depth: int,
    inherited: str | None,
) -> str | None:
    """Determine inherited folder-level risk context as we descend."""
    if folder_name_lower in EPHEMERAL_DIRS:
        return "ephemeral"
    if inherited == "ephemeral":
        return "ephemeral"
    if inherited == "reinstallable":
        return "reinstallable"
    if inherited == "system_critical":
        return "system_critical"

    if depth == 1 and folder_name_lower in SYSTEM_CRITICAL_DIRS:
        return "system_critical"
    if folder_name_lower == "appdata" and depth <= 3:
        return "system_critical"
    if folder_name_lower in REINSTALLABLE_DIRS:
        return "reinstallable"
    if depth >= 2 and folder_name_lower in PROJECT_BUILD_DIRS:
        return "reinstallable"
    if folder_name_lower in SOFT_EPHEMERAL_DIRS:
        return "ephemeral_soft"
    return inherited


def _classify_file(name_lower: str, ext_lower: str, depth: int, folder_ctx: str | None) -> str:
    """Classify a file purely from its name, extension, depth, and folder context."""
    if depth == 0 and name_lower in SYSTEM_CRITICAL_ROOT_FILES:
        return "system_critical"
    if folder_ctx in ("ephemeral", "system_critical", "reinstallable"):
        return folder_ctx
    if ext_lower in EPHEMERAL_EXTS or name_lower in ("thumbs.db", "desktop.ini", ".ds_store"):
        return "ephemeral"
    if ext_lower in HIGH_VALUE_EXTS:
        return "high_value_personal"
    if folder_ctx == "ephemeral_soft":
        return "ephemeral"
    if ext_lower in REINSTALLABLE_EXTS:
        return "reinstallable"
    return "other"


def _check_pc_relevance(target: Path, root_entry_names_lower: set[str]) -> list[str]:
    """Check read-only environment variables and root markers for PC/OS relevance."""
    signals: list[str] = []
    target_norm = os.path.normcase(os.path.normpath(str(target.resolve())))
    target_drive = os.path.normcase(target.resolve().drive)

    if target_drive:
        for env_key in ENV_KEYS_TO_CHECK:
            val = os.environ.get(env_key, "")
            if not val:
                continue
            val_norm = os.path.normcase(os.path.normpath(val))
            val_drive = os.path.normcase(Path(val).drive)
            if _is_drive_root(target):
                if val_drive == target_drive:
                    signals.append(f"ENV %{env_key}% points to this drive ({val})")
            else:
                if val_norm == target_norm or val_norm.startswith(target_norm + os.sep):
                    signals.append(f"ENV %{env_key}% is inside target ({val})")

        path_env = os.environ.get("PATH", "")
        path_hits: list[str] = []
        for entry in path_env.split(os.pathsep):
            entry = entry.strip()
            if not entry:
                continue
            entry_norm = os.path.normcase(os.path.normpath(entry))
            if _is_drive_root(target):
                if os.path.normcase(Path(entry).drive) == target_drive:
                    path_hits.append(entry)
            elif entry_norm == target_norm or entry_norm.startswith(target_norm + os.sep):
                path_hits.append(entry)
        if path_hits:
            sample = ", ".join(path_hits[:3])
            suffix = f" (+{len(path_hits) - 3} more)" if len(path_hits) > 3 else ""
            signals.append(
                f"System/User PATH references {len(path_hits)} location(s) here: {sample}{suffix}"
            )

    os_markers = sorted(
        (root_entry_names_lower & (SYSTEM_CRITICAL_DIRS | SYSTEM_CRITICAL_ROOT_FILES))
        - {"system volume information"}
    )
    if os_markers:
        signals.append(f"Root contains OS/system markers: {', '.join(os_markers)}")

    return signals


def _is_reparse_or_link(entry: os.DirEntry[str]) -> bool:
    """Return True for symlinks or Windows reparse points/junctions (never traverse)."""
    try:
        if entry.is_symlink():
            return True
    except OSError:
        return True
    if os.name == "nt":
        # On Windows, DirEntry.stat(follow_symlinks=False) uses cached WIN32_FIND_DATA
        # attributes with zero extra syscalls and works across Python 3.10+.
        reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
        try:
            st = entry.stat(follow_symlinks=False)
            if getattr(st, "st_file_attributes", 0) & reparse_flag:
                return True
        except OSError:
            return True
    return False


@dataclass
class _SubtreeResult:
    node: DirStats
    risk_file_counts: dict[str, int]
    ext_bytes: dict[str, int]
    ext_counts: dict[str, int]
    skipped_links: int
    access_denied_samples: list[str]
    git_repo_samples: list[str]


def _scan_subtree(
    dir_path: str,
    dir_name: str,
    depth: int,
    max_tree_depth: int,
    inherited_ctx: str | None,
) -> _SubtreeResult:
    """Iteratively scan a directory subtree using os.scandir() metadata only."""
    root_ctx = _classify_folder_context(dir_name.lower(), depth, inherited_ctx)
    root_node = DirStats(path=dir_path, name=dir_name, depth=depth)

    risk_file_counts: dict[str, int] = {k: 0 for k in RISK_TIERS}
    ext_bytes: dict[str, int] = {}
    ext_counts: dict[str, int] = {}
    skipped_links = 0
    access_denied_samples: list[str] = []
    git_repo_samples: list[str] = []

    stack: list[tuple[str, str, int, str | None, tuple[DirStats, ...]]] = [
        (to_fs_path(Path(dir_path)), dir_path, depth, root_ctx, (root_node,))
    ]

    while stack:
        fs_cur, disp_cur, cur_depth, cur_ctx, ancestors = stack.pop()
        if os.name == "nt" and len(fs_cur) >= 240 and not fs_cur.startswith("\\\\?\\"):
            fs_cur = to_fs_path(fs_cur)
        try:
            it = os.scandir(fs_cur)
        except OSError:
            for anc in ancestors:
                anc.access_denied_count += 1
            if len(access_denied_samples) < 25:
                access_denied_samples.append(disp_cur)
            continue

        with it:
            for entry in it:
                if _is_reparse_or_link(entry):
                    skipped_links += 1
                    continue

                entry_name = entry.name
                entry_lower = entry_name.lower()

                try:
                    is_dir = entry.is_dir(follow_symlinks=False)
                except OSError:
                    for anc in ancestors:
                        anc.access_denied_count += 1
                    if len(access_denied_samples) < 25:
                        access_denied_samples.append(os.path.join(disp_cur, entry_name))
                    continue

                if is_dir:
                    child_disp = os.path.join(disp_cur, entry_name)
                    for anc in ancestors:
                        anc.dir_count += 1

                    if entry_lower == ".git":
                        for anc in ancestors:
                            anc.git_repo_count += 1
                        if len(git_repo_samples) < 25:
                            git_repo_samples.append(disp_cur)

                    next_depth = cur_depth + 1
                    next_ctx = _classify_folder_context(entry_lower, next_depth, cur_ctx)
                    if next_depth <= max_tree_depth:
                        child_node = DirStats(path=child_disp, name=entry_name, depth=next_depth)
                        ancestors[-1].children.append(child_node)
                        next_ancestors = ancestors + (child_node,)
                    else:
                        next_ancestors = ancestors

                    stack.append((entry.path, child_disp, next_depth, next_ctx, next_ancestors))
                else:
                    try:
                        st = entry.stat(follow_symlinks=False)
                        size = int(st.st_size)
                    except OSError:
                        for anc in ancestors:
                            anc.access_denied_count += 1
                        continue

                    _, ext = os.path.splitext(entry_lower)
                    ext_key = ext if ext else "<no_ext>"
                    tier = _classify_file(entry_lower, ext, cur_depth, cur_ctx)

                    risk_file_counts[tier] += 1
                    ext_bytes[ext_key] = ext_bytes.get(ext_key, 0) + size
                    ext_counts[ext_key] = ext_counts.get(ext_key, 0) + 1

                    for anc in ancestors:
                        anc.total_bytes += size
                        anc.file_count += 1
                        anc.risk_bytes[tier] += size

    return _SubtreeResult(
        node=root_node,
        risk_file_counts=risk_file_counts,
        ext_bytes=ext_bytes,
        ext_counts=ext_counts,
        skipped_links=skipped_links,
        access_denied_samples=access_denied_samples,
        git_repo_samples=git_repo_samples,
    )


def _compute_verdict(
    *,
    is_drive_root: bool,
    pc_signals: list[str],
    risk_bytes: dict[str, int],
    scanned_bytes: int,
    git_repo_count: int,
    access_denied_count: int,
    unaccounted_bytes: int,
) -> tuple[str, list[str]]:
    """Produce a conservative format/damage safety verdict from metadata signals."""
    reasons: list[str] = []
    other_bytes = risk_bytes.get("other", 0)
    significant_unclassified = other_bytes >= 100 * 1024**2 or (
        scanned_bytes > 0 and other_bytes >= 1024**2 and (other_bytes / scanned_bytes) >= 0.25
    )

    if pc_signals:
        reasons.extend(pc_signals)
    if risk_bytes.get("system_critical", 0) > 0:
        reasons.append(
            f"Contains {format_bytes(risk_bytes['system_critical'])} of OS/system-critical files."
        )
    if risk_bytes.get("high_value_personal", 0) > 0:
        reasons.append(
            f"Contains {format_bytes(risk_bytes['high_value_personal'])} of high-value "
            "personal/work files (media, documents, archives, code, or keys)."
        )
    if git_repo_count > 0:
        reasons.append(f"Contains {git_repo_count} Git repository folder(s) (.git).")
    if access_denied_count > 0:
        reasons.append(
            f"{access_denied_count} path(s) could not be read without elevated privileges."
        )
    if is_drive_root and unaccounted_bytes >= 1024**3:
        reasons.append(
            f"{format_bytes(unaccounted_bytes)} of used volume space is outside unprivileged "
            "scan visibility (e.g., System Volume Information / Shadow Copies / protected folders)."
        )
    if significant_unclassified:
        reasons.append(
            f"Contains {format_bytes(other_bytes)} of unclassified files whose importance "
            "cannot be determined from extensions alone."
        )

    if pc_signals or risk_bytes.get("system_critical", 0) > 0:
        return "DO NOT FORMAT", reasons
    if risk_bytes.get("high_value_personal", 0) > 0 or git_repo_count > 0:
        return "BACKUP REQUIRED", reasons
    if access_denied_count > 0 or (is_drive_root and unaccounted_bytes >= 1024**3):
        return "CAUTION (UNREADABLE DATA)", reasons
    if significant_unclassified:
        return "CAUTION (UNCLASSIFIED DATA)", reasons

    if not reasons:
        reasons.append(
            "Only ephemeral caches, re-installable software, or minimal unclassified files "
            "were observed (metadata-only check)."
        )
    return "LIKELY SAFE", reasons


def analyze_path(
    target: Path,
    *,
    max_depth: int = 2,
    max_workers: int | None = None,
) -> DriveAnalysisResult:
    """Analyze drive or folder storage occupation using pure read-only metadata traversal."""
    t0 = time.perf_counter()
    resolved = target.resolve()
    if not resolved.exists() or not resolved.is_dir():
        raise FileNotFoundError(f"Target path does not exist or is not a directory: {target}")

    is_root = _is_drive_root(resolved)
    usage = shutil.disk_usage(to_fs_path(resolved))

    root_node = DirStats(
        path=str(resolved),
        name=str(resolved) if is_root else resolved.name,
        depth=0,
    )
    risk_file_counts: dict[str, int] = {k: 0 for k in RISK_TIERS}
    ext_bytes: dict[str, int] = {}
    ext_counts: dict[str, int] = {}
    skipped_links = 0
    access_denied_samples: list[str] = []
    git_repo_samples: list[str] = []
    root_entry_names_lower: set[str] = set()
    top_subdirs: list[tuple[str, str]] = []

    try:
        with os.scandir(to_fs_path(resolved)) as it:
            for entry in it:
                root_entry_names_lower.add(entry.name.lower())
                if _is_reparse_or_link(entry):
                    skipped_links += 1
                    continue

                child_disp = os.path.join(str(resolved), entry.name)
                try:
                    is_dir = entry.is_dir(follow_symlinks=False)
                except OSError:
                    root_node.access_denied_count += 1
                    if len(access_denied_samples) < 25:
                        access_denied_samples.append(child_disp)
                    continue

                if is_dir:
                    root_node.dir_count += 1
                    if entry.name.lower() == ".git":
                        root_node.git_repo_count += 1
                        git_repo_samples.append(str(resolved))
                    top_subdirs.append((child_disp, entry.name))
                else:
                    try:
                        st = entry.stat(follow_symlinks=False)
                        size = int(st.st_size)
                    except OSError:
                        root_node.access_denied_count += 1
                        continue

                    name_lower = entry.name.lower()
                    _, ext = os.path.splitext(name_lower)
                    ext_key = ext if ext else "<no_ext>"
                    tier = _classify_file(name_lower, ext, 0, None)

                    root_node.total_bytes += size
                    root_node.file_count += 1
                    root_node.risk_bytes[tier] += size
                    risk_file_counts[tier] += 1
                    ext_bytes[ext_key] = ext_bytes.get(ext_key, 0) + size
                    ext_counts[ext_key] = ext_counts.get(ext_key, 0) + 1
    except OSError:
        root_node.access_denied_count += 1
        access_denied_samples.append(str(resolved))

    worker_count = max_workers or min(8, max(2, os.cpu_count() or 4))
    effective_depth = max(1, max_depth)

    if top_subdirs:
        with ThreadPoolExecutor(max_workers=min(worker_count, len(top_subdirs))) as pool:
            futures = [
                pool.submit(_scan_subtree, disp, name, 1, effective_depth, None)
                for disp, name in top_subdirs
            ]
            for fut in as_completed(futures):
                sub = fut.result()
                root_node.children.append(sub.node)
                root_node.total_bytes += sub.node.total_bytes
                root_node.file_count += sub.node.file_count
                root_node.dir_count += sub.node.dir_count
                root_node.access_denied_count += sub.node.access_denied_count
                root_node.git_repo_count += sub.node.git_repo_count
                skipped_links += sub.skipped_links

                for tier in RISK_TIERS:
                    root_node.risk_bytes[tier] += sub.node.risk_bytes[tier]
                    risk_file_counts[tier] += sub.risk_file_counts[tier]
                for ext_k, b_val in sub.ext_bytes.items():
                    ext_bytes[ext_k] = ext_bytes.get(ext_k, 0) + b_val
                for ext_k, c_val in sub.ext_counts.items():
                    ext_counts[ext_k] = ext_counts.get(ext_k, 0) + c_val
                for s in sub.access_denied_samples:
                    if len(access_denied_samples) < 25:
                        access_denied_samples.append(s)
                for g in sub.git_repo_samples:
                    if len(git_repo_samples) < 25:
                        git_repo_samples.append(g)

    def _sort_tree(node: DirStats) -> None:
        node.children.sort(key=lambda c: (-c.total_bytes, c.name.lower()))
        for ch in node.children:
            _sort_tree(ch)

    _sort_tree(root_node)

    unaccounted = max(0, usage.used - root_node.total_bytes) if is_root else 0
    pc_signals = _check_pc_relevance(resolved, root_entry_names_lower)
    verdict, verdict_reasons = _compute_verdict(
        is_drive_root=is_root,
        pc_signals=pc_signals,
        risk_bytes=root_node.risk_bytes,
        scanned_bytes=root_node.total_bytes,
        git_repo_count=root_node.git_repo_count,
        access_denied_count=root_node.access_denied_count,
        unaccounted_bytes=unaccounted,
    )

    top_exts = sorted(
        [(ext, b_val, ext_counts[ext]) for ext, b_val in ext_bytes.items()],
        key=lambda item: (-item[1], item[0]),
    )[:15]

    elapsed = time.perf_counter() - t0
    return DriveAnalysisResult(
        target_path=str(resolved),
        is_drive_root=is_root,
        elapsed_seconds=round(elapsed, 3),
        volume_total_bytes=usage.total,
        volume_used_bytes=usage.used,
        volume_free_bytes=usage.free,
        scanned_bytes=root_node.total_bytes,
        unaccounted_bytes=unaccounted,
        total_files=root_node.file_count,
        total_dirs=root_node.dir_count,
        skipped_links=skipped_links,
        access_denied_count=root_node.access_denied_count,
        access_denied_samples=access_denied_samples,
        git_repo_count=root_node.git_repo_count,
        git_repo_samples=git_repo_samples,
        pc_relevance_signals=pc_signals,
        risk_bytes=dict(root_node.risk_bytes),
        risk_file_counts=risk_file_counts,
        top_extensions=top_exts,
        root_tree=root_node,
        verdict=verdict,
        verdict_reasons=verdict_reasons,
    )


def _dir_to_dict(node: DirStats, top_n: int, denom_bytes: int) -> dict[str, Any]:
    pct = (node.total_bytes / denom_bytes * 100.0) if denom_bytes > 0 else 0.0
    return {
        "path": node.path,
        "name": node.name,
        "depth": node.depth,
        "bytes": node.total_bytes,
        "size_human": format_bytes(node.total_bytes),
        "percent": round(pct, 2),
        "file_count": node.file_count,
        "dir_count": node.dir_count,
        "access_denied_count": node.access_denied_count,
        "git_repo_count": node.git_repo_count,
        "primary_risk": node.primary_risk,
        "risk_bytes": dict(node.risk_bytes),
        "children": [_dir_to_dict(ch, top_n, denom_bytes) for ch in node.children[:top_n]],
    }


def analysis_to_dict(result: DriveAnalysisResult, *, top_n: int = 15) -> dict[str, Any]:
    """Serialize DriveAnalysisResult to a JSON-compatible dictionary."""
    denom = result.volume_used_bytes if result.is_drive_root else result.scanned_bytes
    return {
        "mode": "read_only_metadata",
        "target_path": result.target_path,
        "is_drive_root": result.is_drive_root,
        "elapsed_seconds": result.elapsed_seconds,
        "verdict": result.verdict,
        "verdict_reasons": result.verdict_reasons,
        "pc_relevance_signals": result.pc_relevance_signals,
        "volume": {
            "total_bytes": result.volume_total_bytes,
            "total_human": format_bytes(result.volume_total_bytes),
            "used_bytes": result.volume_used_bytes,
            "used_human": format_bytes(result.volume_used_bytes),
            "free_bytes": result.volume_free_bytes,
            "free_human": format_bytes(result.volume_free_bytes),
            "scanned_bytes": result.scanned_bytes,
            "scanned_human": format_bytes(result.scanned_bytes),
            "unaccounted_bytes": result.unaccounted_bytes,
            "unaccounted_human": format_bytes(result.unaccounted_bytes),
        },
        "counts": {
            "total_files": result.total_files,
            "total_dirs": result.total_dirs,
            "skipped_links": result.skipped_links,
            "access_denied_count": result.access_denied_count,
            "git_repo_count": result.git_repo_count,
        },
        "risk_breakdown": {
            tier: {
                "bytes": result.risk_bytes.get(tier, 0),
                "size_human": format_bytes(result.risk_bytes.get(tier, 0)),
                "file_count": result.risk_file_counts.get(tier, 0),
                "percent_of_scanned": round(
                    (result.risk_bytes.get(tier, 0) / result.scanned_bytes * 100.0)
                    if result.scanned_bytes > 0
                    else 0.0,
                    2,
                ),
            }
            for tier in RISK_TIERS
        },
        "top_extensions": [
            {
                "extension": ext,
                "bytes": b_val,
                "size_human": format_bytes(b_val),
                "file_count": cnt,
            }
            for ext, b_val, cnt in result.top_extensions
        ],
        "access_denied_samples": result.access_denied_samples,
        "git_repo_samples": result.git_repo_samples,
        "directory_tree": _dir_to_dict(result.root_tree, top_n=top_n, denom_bytes=denom),
    }


def format_analysis_text(result: DriveAnalysisResult, *, top_n: int = 15) -> str:
    """Render a compact, readable terminal report (stdout only)."""
    lines: list[str] = []
    denom = result.volume_used_bytes if result.is_drive_root else result.scanned_bytes

    lines.append("=== Drive Storage Analysis (READ-ONLY METADATA) ===")
    lines.append(f"Target       : {result.target_path}")
    lines.append(
        f"Scan time    : {result.elapsed_seconds:.2f}s | Files: {result.total_files:,} | "
        f"Dirs: {result.total_dirs:,} | Links skipped: {result.skipped_links:,}"
    )
    lines.append(
        f"Volume       : Total {format_bytes(result.volume_total_bytes)} | "
        f"Used {format_bytes(result.volume_used_bytes)} | "
        f"Free {format_bytes(result.volume_free_bytes)}"
    )
    lines.append(f"Scanned      : {format_bytes(result.scanned_bytes)}")
    if result.is_drive_root and result.unaccounted_bytes > 0:
        lines.append(
            f"Unaccounted  : {format_bytes(result.unaccounted_bytes)} "
            "(hidden/protected system data, shadow copies, or filesystem overhead)"
        )
    lines.append("")
    lines.append(f"SAFETY VERDICT: [{result.verdict}]")
    for reason in result.verdict_reasons:
        lines.append(f"  - {reason}")

    lines.append("")
    lines.append("--- Risk Breakdown (by metadata & path heuristics) ---")
    tier_labels = {
        "system_critical": "1. System / OS Critical",
        "high_value_personal": "2. High-Value Personal / Work",
        "reinstallable": "3. Re-installable / Recoverable",
        "ephemeral": "4. Ephemeral / Cache & Temp",
        "other": "5. Other / Unclassified",
    }
    for tier in RISK_TIERS:
        b_val = result.risk_bytes.get(tier, 0)
        f_cnt = result.risk_file_counts.get(tier, 0)
        pct = (b_val / result.scanned_bytes * 100.0) if result.scanned_bytes > 0 else 0.0
        lines.append(
            f"  {tier_labels[tier]:<33} {format_bytes(b_val):>11} ({pct:5.1f}%)  [{f_cnt:,} files]"
        )

    lines.append("")
    lines.append(f"--- Subdirectory Occupation (Top {top_n} per level) ---")

    def _render_children(node: DirStats, indent: str) -> None:
        for child in node.children[:top_n]:
            pct = (child.total_bytes / denom * 100.0) if denom > 0 else 0.0
            tag = child.primary_risk.upper()
            denied = f", {child.access_denied_count} denied" if child.access_denied_count else ""
            git_note = f", {child.git_repo_count} git" if child.git_repo_count else ""
            lines.append(
                f"{indent}{format_bytes(child.total_bytes):>11} ({pct:5.1f}%)  "
                f"[{tag:<19}]  {child.name}/  ({child.file_count:,} files{git_note}{denied})"
            )
            if child.children:
                _render_children(child, indent + "    ")

    if result.root_tree.children:
        _render_children(result.root_tree, "  ")
    else:
        lines.append("  (No subdirectories found)")

    if result.top_extensions:
        lines.append("")
        lines.append("--- Top File Extensions by Size ---")
        for ext, b_val, cnt in result.top_extensions[:10]:
            pct = (b_val / result.scanned_bytes * 100.0) if result.scanned_bytes > 0 else 0.0
            lines.append(f"  {ext:<12} {format_bytes(b_val):>11} ({pct:5.1f}%)  [{cnt:,} files]")

    if result.access_denied_samples:
        lines.append("")
        lines.append(
            f"--- Access Denied Paths ({result.access_denied_count} total, showing up to 10) ---"
        )
        for p in result.access_denied_samples[:10]:
            lines.append(f"  - {p}")

    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="analyze_drive.py",
        description=(
            "Pure read-only metadata analysis of a drive or directory's storage "
            "occupation and format/damage risk."
        ),
    )
    parser.add_argument("target", help="Drive root (e.g. C:\\, F:\\) or directory path to analyze.")
    parser.add_argument(
        "--depth",
        type=int,
        default=2,
        help="Subdirectory tree depth to display (default: 2).",
    )
    parser.add_argument(
        "--top",
        type=int,
        default=15,
        help="Maximum subdirectories to show per level (default: 15).",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=None,
        help="Parallel worker threads for os.scandir traversal (default: auto).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output structured JSON to stdout instead of a text report.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        result = analyze_path(
            Path(args.target),
            max_depth=args.depth,
            max_workers=args.workers,
        )
    except FileNotFoundError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(analysis_to_dict(result, top_n=args.top), indent=2, ensure_ascii=False))
    else:
        print(format_analysis_text(result, top_n=args.top))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
