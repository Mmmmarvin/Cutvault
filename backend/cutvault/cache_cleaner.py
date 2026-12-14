"""Cross-platform NLE cache scanner & safe cleaner.

Supported editors:
- macOS: Final Cut Pro (.fcpbundle / .fcpcache) + Adobe Premiere Pro + JianyingPro (if present)
- Windows: Adobe Premiere Pro + JianyingPro / CapCut (Professional)

Safety guarantees:
- Strict whitelist of regenerable cache directories only; originals, proxies, project databases,
  draft_content.json, and auto-saves are NEVER targeted.
- Symlinks and special files are rejected before any removal.
- Detects running target editor process and blocks deletion while the editor is open.
- Supports both reversible system Trash (via send2trash) and permanent removal with JSON journal.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from send2trash import send2trash

FCP_ALLOWED_RENDER_SUBDIRS = ("High Quality Media", "Thumbnail Media", "Peaks Data")
PR_COMMON_CACHE_SUBDIRS = ("Media Cache", "Media Cache Files", "Peak Files", "PTX", "Team Projects Cache")
PR_PROJECT_PREVIEW_DIRS = ("Adobe Premiere Pro Video Previews", "Adobe Premiere Pro Audio Previews")
JIANYING_SAFE_CACHE_SUBDIRS = ("Cache", "cache", "proxy_cache", "video_cache", "audio_cache")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _dir_size_and_safe(path: Path) -> tuple[int, bool, str]:
    """Compute logical file size recursively while verifying no symlinks exist inside."""
    if path.is_symlink():
        return 0, False, f"跳过符号链接：{path}"
    if not path.exists() or not path.is_dir():
        return 0, False, ""
    total = 0
    try:
        for root, dirs, files in os.walk(path, followlinks=False):
            root_p = Path(root)
            for d in dirs:
                dp = root_p / d
                if dp.is_symlink():
                    return 0, False, f"目录内含符号链接，已保护跳过：{dp}"
            for f in files:
                fp = root_p / f
                if fp.is_symlink():
                    return 0, False, f"文件为符号链接，已保护跳过：{fp}"
                try:
                    st = fp.lstat()
                    total += st.st_size
                except OSError:
                    continue
    except OSError as exc:
        return 0, False, f"无法读取 {path}：{exc}"
    return total, True, ""


def detect_running_editors() -> dict[str, bool]:
    """Check whether Final Cut Pro, Premiere Pro, or JianyingPro/CapCut are running."""
    result = {"fcp": False, "premiere": False, "jianying": False}
    try:
        if sys.platform == "darwin":
            out = subprocess.check_output(["ps", "-Ax", "-o", "comm="], text=True, errors="ignore")
            lines = [line.strip().lower() for line in out.splitlines()]
            for line in lines:
                if line.endswith("/final cut pro") or line == "final cut pro":
                    result["fcp"] = True
                if "adobe premiere pro" in line:
                    result["premiere"] = True
                if "jianyingpro" in line or "videofusion-macos" in line or "/capcut" in line:
                    result["jianying"] = True
        elif os.name == "nt":
            out = subprocess.check_output(
                ["tasklist", "/FO", "CSV", "/NH"],
                text=True,
                errors="ignore",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            lower = out.lower()
            if "adobe premiere pro.exe" in lower:
                result["premiere"] = True
            if "jianyingpro.exe" in lower or "capcut.exe" in lower:
                result["jianying"] = True
    except Exception:
        pass
    return result


def _discover_fcp_targets(extra_roots: list[Path]) -> tuple[list[dict[str, Any]], list[str]]:
    """Discover Final Cut Pro .fcpbundle libraries and .fcpcache packages (macOS or synthetic test roots)."""
    items: list[dict[str, Any]] = []
    issues: list[str] = []
    roots: list[Path] = []
    seen_roots: set[str] = set()

    def add_root(p: Path) -> None:
        if not p.exists() or p.is_symlink():
            return
        key = str(p.resolve())
        if key not in seen_roots:
            seen_roots.add(key)
            roots.append(p)

    for r in extra_roots:
        add_root(r)

    if sys.platform == "darwin":
        add_root(Path.home() / "Movies")
        volumes = Path("/Volumes")
        if volumes.exists():
            try:
                for vol in volumes.iterdir():
                    if vol.is_dir() and not vol.is_symlink() and os.access(vol, os.W_OK):
                        # Skip root disk symlink (usually Macintosh HD)
                        add_root(vol)
            except OSError:
                pass

    discovered_bundles: list[Path] = []
    seen_bundles: set[str] = set()

    for root in roots:
        if root.suffix.lower() in (".fcpbundle", ".fcpcache"):
            key = str(root.resolve())
            if key not in seen_bundles:
                seen_bundles.add(key)
                discovered_bundles.append(root)
            continue
        try:
            for dirpath, dirnames, _ in os.walk(root, followlinks=False):
                dp = Path(dirpath)
                # Keep depth shallow on large volumes and skip backups / hidden dirs
                rel_depth = len(dp.relative_to(root).parts)
                kept: list[str] = []
                for name in dirnames:
                    if name.startswith(".") or name == "Final Cut Backups" or name == ".Trashes":
                        continue
                    child = dp / name
                    if child.is_symlink():
                        continue
                    low = name.lower()
                    if low.endswith(".fcpbundle") or low.endswith(".fcpcache"):
                        key = str(child.resolve())
                        if key not in seen_bundles:
                            seen_bundles.add(key)
                            discovered_bundles.append(child)
                        continue  # don't descend further inside bundle
                    if rel_depth < 3:
                        kept.append(name)
                dirnames[:] = kept
        except OSError as exc:
            issues.append(f"跳过不可访问目录 {root}：{exc}")

    for bundle in discovered_bundles:
        is_ext_cache = bundle.suffix.lower() == ".fcpcache"
        candidates: list[dict[str, Any]] = []
        total_bundle_bytes, _, _ = _dir_size_and_safe(bundle)

        def collect_render_dir(render_dir: Path, label_prefix: str) -> None:
            for sub in FCP_ALLOWED_RENDER_SUBDIRS:
                target = render_dir / sub
                if not target.exists() or not target.is_dir():
                    continue
                sz, safe, err = _dir_size_and_safe(target)
                if not safe:
                    if err:
                        issues.append(err)
                    continue
                if sz > 0:
                    candidates.append({
                        "path": str(target.resolve()),
                        "label": f"{label_prefix}{sub}",
                        "bytes": sz,
                    })

        if is_ext_cache:
            root_render = bundle / "Render Files"
            if root_render.is_dir() and not root_render.is_symlink():
                collect_render_dir(root_render, "")
            try:
                for child in bundle.iterdir():
                    if child.is_dir() and not child.is_symlink():
                        ev_render = child / "Render Files"
                        if ev_render.is_dir() and not ev_render.is_symlink():
                            collect_render_dir(ev_render, f"{child.name} / ")
            except OSError:
                pass
        else:
            try:
                for event_dir in bundle.iterdir():
                    if not event_dir.is_dir() or event_dir.is_symlink():
                        continue
                    # Safety invariant: event MUST contain CurrentVersion.fcpevent
                    if not (event_dir / "CurrentVersion.fcpevent").is_file():
                        continue
                    ev_render = event_dir / "Render Files"
                    if ev_render.is_dir() and not ev_render.is_symlink():
                        collect_render_dir(ev_render, f"{event_dir.name} / ")
            except OSError as exc:
                issues.append(f"无法读取资源库 {bundle.name}：{exc}")

        cache_bytes = sum(c["bytes"] for c in candidates)
        items.append({
            "id": str(bundle.resolve()),
            "editor": "fcp",
            "editorLabel": "Final Cut Pro",
            "name": bundle.stem,
            "kindLabel": "外置缓存包" if is_ext_cache else "FCP 工程资源库",
            "path": str(bundle.resolve()),
            "totalBytes": max(total_bundle_bytes, cache_bytes),
            "cacheBytes": cache_bytes,
            "cacheFraction": (cache_bytes / total_bundle_bytes) if total_bundle_bytes > 0 else 0.0,
            "candidates": candidates,
        })
    return items, issues


def _discover_premiere_targets(extra_roots: list[Path]) -> tuple[list[dict[str, Any]], list[str]]:
    """Discover Adobe Premiere Pro global Media Cache & project Video/Audio Previews."""
    items: list[dict[str, Any]] = []
    issues: list[str] = []

    common_bases: list[Path] = []
    if sys.platform == "darwin":
        common_bases.append(Path.home() / "Library" / "Application Support" / "Adobe" / "Common")
    elif os.name == "nt":
        appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        common_bases.append(Path(appdata) / "Adobe" / "Common")

    for base in common_bases:
        if not base.is_dir() or base.is_symlink():
            continue
        candidates: list[dict[str, Any]] = []
        for sub in PR_COMMON_CACHE_SUBDIRS:
            target = base / sub
            if target.is_dir() and not target.is_symlink():
                sz, safe, err = _dir_size_and_safe(target)
                if not safe:
                    if err:
                        issues.append(err)
                    continue
                if sz > 0:
                    candidates.append({
                        "path": str(target.resolve()),
                        "label": sub,
                        "bytes": sz,
                    })
        if candidates:
            cache_bytes = sum(c["bytes"] for c in candidates)
            items.append({
                "id": str(base.resolve()),
                "editor": "premiere",
                "editorLabel": "Premiere Pro",
                "name": "Premiere Pro 全局媒体缓存",
                "kindLabel": "Media Cache / Peak Files",
                "path": str(base.resolve()),
                "totalBytes": cache_bytes,
                "cacheBytes": cache_bytes,
                "cacheFraction": 1.0,
                "candidates": candidates,
            })

    # Scan user-added roots for Premiere Pro Video/Audio Preview folders
    seen_preview_parents: set[str] = set()
    for root in extra_roots:
        if not root.is_dir() or root.is_symlink():
            continue
        try:
            for dirpath, dirnames, _ in os.walk(root, followlinks=False):
                dp = Path(dirpath)
                rel_depth = len(dp.relative_to(root).parts)
                found_previews: list[dict[str, Any]] = []
                kept: list[str] = []
                for name in dirnames:
                    child = dp / name
                    if child.is_symlink() or name.startswith("."):
                        continue
                    if name in PR_PROJECT_PREVIEW_DIRS:
                        sz, safe, err = _dir_size_and_safe(child)
                        if not safe:
                            if err:
                                issues.append(err)
                            continue
                        if sz > 0:
                            found_previews.append({
                                "path": str(child.resolve()),
                                "label": name,
                                "bytes": sz,
                            })
                    elif rel_depth < 3 and not name.lower().endswith((".fcpbundle", ".fcpcache")):
                        kept.append(name)
                if found_previews:
                    parent_key = str(dp.resolve())
                    if parent_key not in seen_preview_parents:
                        seen_preview_parents.add(parent_key)
                        cbytes = sum(c["bytes"] for c in found_previews)
                        items.append({
                            "id": f"pr-preview::{parent_key}",
                            "editor": "premiere",
                            "editorLabel": "Premiere Pro",
                            "name": f"{dp.name}（预览缓存）",
                            "kindLabel": "Pr 工程渲染预览",
                            "path": parent_key,
                            "totalBytes": cbytes,
                            "cacheBytes": cbytes,
                            "cacheFraction": 1.0,
                            "candidates": found_previews,
                        })
                dirnames[:] = kept
        except OSError as exc:
            issues.append(f"跳过不可访问目录 {root}：{exc}")

    return items, issues


def _discover_jianying_targets(extra_roots: list[Path]) -> tuple[list[dict[str, Any]], list[str]]:
    """Discover JianyingPro / CapCut regenerable cache folders (never touching draft JSONs or originals)."""
    items: list[dict[str, Any]] = []
    issues: list[str] = []

    default_cache_roots: list[tuple[str, Path]] = []
    if os.name == "nt":
        local_app = Path(os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local"))
        default_cache_roots.append(("剪映专业版 · 应用缓存", local_app / "JianyingPro" / "User Data" / "Cache"))
        default_cache_roots.append(("CapCut · 应用缓存", local_app / "CapCut" / "User Data" / "Cache"))
    elif sys.platform == "darwin":
        default_cache_roots.append(("剪映专业版 · 应用缓存", Path.home() / "Movies" / "JianyingPro" / "User Data" / "Cache"))
        default_cache_roots.append(("CapCut · 应用缓存", Path.home() / "Movies" / "CapCut" / "User Data" / "Cache"))

    seen_ids: set[str] = set()

    for label, cache_root in default_cache_roots:
        if not cache_root.is_dir() or cache_root.is_symlink():
            continue
        candidates: list[dict[str, Any]] = []
        try:
            for child in cache_root.iterdir():
                if not child.is_dir() or child.is_symlink():
                    continue
                sz, safe, err = _dir_size_and_safe(child)
                if not safe:
                    if err:
                        issues.append(err)
                    continue
                if sz > 0:
                    candidates.append({
                        "path": str(child.resolve()),
                        "label": child.name,
                        "bytes": sz,
                    })
        except OSError as exc:
            issues.append(f"无法读取剪映缓存 {cache_root}：{exc}")
            continue
        if candidates:
            cid = str(cache_root.resolve())
            seen_ids.add(cid)
            cbytes = sum(c["bytes"] for c in candidates)
            items.append({
                "id": cid,
                "editor": "jianying",
                "editorLabel": "剪映专业版",
                "name": label,
                "kindLabel": "素材与渲染临时缓存",
                "path": cid,
                "totalBytes": cbytes,
                "cacheBytes": cbytes,
                "cacheFraction": 1.0,
                "candidates": candidates,
            })

    # Also check user-added custom JianyingPro Drafts/Cache folders safely (up to 2 levels deep)
    jy_roots: list[Path] = []
    for root in extra_roots:
        if not root.is_dir() or root.is_symlink():
            continue
        low = root.name.lower()
        if "jianying" in low or "capcut" in low or "剪映" in root.name:
            jy_roots.append(root)
        else:
            try:
                for child in root.iterdir():
                    if child.is_dir() and not child.is_symlink():
                        cl = child.name.lower()
                        if "jianying" in cl or "capcut" in cl or "剪映" in child.name:
                            jy_roots.append(child)
            except OSError:
                pass

    for jy_dir in jy_roots:
        candidates = []
        for sub in ("Cache", "cache", "proxy_cache", "Resources/video_cache", "Resources/audio_cache"):
            target = jy_dir / sub
            if target.is_dir() and not target.is_symlink():
                sz, safe, err = _dir_size_and_safe(target)
                if safe and sz > 0:
                    candidates.append({"path": str(target.resolve()), "label": sub, "bytes": sz})
        if candidates:
            cid = f"jy::{jy_dir.resolve()}"
            if cid not in seen_ids:
                seen_ids.add(cid)
                cbytes = sum(c["bytes"] for c in candidates)
                items.append({
                    "id": cid,
                    "editor": "jianying",
                    "editorLabel": "剪映专业版",
                    "name": f"{jy_dir.name}（剪映缓存）",
                    "kindLabel": "剪映缓存目录",
                    "path": str(jy_dir.resolve()),
                    "totalBytes": cbytes,
                    "cacheBytes": cbytes,
                    "cacheFraction": 1.0,
                    "candidates": candidates,
                })

    return items, issues


def is_whitelisted_cache_path(path: Path) -> bool:
    """Defense-in-depth whitelist verification before any deletion."""
    if path.is_symlink() or not path.is_dir():
        return False
    parts = [p for p in path.resolve().parts]
    low_parts = [p.lower() for p in parts]
    name = path.name

    # 1. Final Cut Pro Render Files whitelist
    if name in FCP_ALLOWED_RENDER_SUBDIRS and len(parts) >= 3 and parts[-2] == "Render Files":
        has_bundle = any(p.endswith((".fcpbundle", ".fcpcache")) for p in low_parts)
        if has_bundle:
            return True

    # 2. Adobe Premiere Pro global cache or project preview whitelist
    if name in PR_COMMON_CACHE_SUBDIRS and len(parts) >= 3 and parts[-2] == "Common" and parts[-3] == "Adobe":
        return True
    if name in PR_PROJECT_PREVIEW_DIRS:
        return True

    # 3. JianyingPro / CapCut cache whitelist (strictly inside Cache or named *_cache)
    if any(("jianying" in p or "capcut" in p or "剪映" in p) for p in low_parts):
        if "cache" in low_parts[:-1] or name.lower() in ("cache", "proxy_cache", "video_cache", "audio_cache"):
            # Never allow deleting draft_content parent directly
            if not (path / "draft_content.json").exists() and not (path / "draft_meta_info.json").exists():
                return True

    return False


class CacheCleanerService:
    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.history_path = self.data_dir / "cleanup-history.json"

    def scan(self, extra_roots: list[str] | None = None, include_defaults: bool = True) -> dict[str, Any]:
        roots = [Path(r).expanduser() for r in (extra_roots or []) if r]
        running = detect_running_editors()
        all_items: list[dict[str, Any]] = []
        all_issues: list[str] = []

        if include_defaults or roots:
            fcp_items, fcp_issues = _discover_fcp_targets(roots if not include_defaults else roots)
            if not include_defaults:
                # Filter FCP items strictly within provided roots (useful for unit tests)
                resolved_roots = [str(r.resolve()) for r in roots if r.exists()]
                fcp_items = [
                    it for it in fcp_items
                    if any(it["path"] == rr or it["path"].startswith(rr + os.sep) for rr in resolved_roots)
                ]
            all_items.extend(fcp_items)
            all_issues.extend(fcp_issues)

            pr_items, pr_issues = _discover_premiere_targets(roots)
            if not include_defaults:
                resolved_roots = [str(r.resolve()) for r in roots if r.exists()]
                pr_items = [
                    it for it in pr_items
                    if any(it["path"] == rr or it["path"].startswith(rr + os.sep) for rr in resolved_roots)
                ]
            all_items.extend(pr_items)
            all_issues.extend(pr_issues)

            jy_items, jy_issues = _discover_jianying_targets(roots)
            if not include_defaults:
                resolved_roots = [str(r.resolve()) for r in roots if r.exists()]
                jy_items = [
                    it for it in jy_items
                    if any(it["path"] == rr or it["path"].startswith(rr + os.sep) for rr in resolved_roots)
                ]
            all_items.extend(jy_items)
            all_issues.extend(jy_issues)

        # Sort largest cleanable cache first
        all_items.sort(key=lambda x: (-x["cacheBytes"], x["name"].lower()))
        total_cache = sum(x["cacheBytes"] for x in all_items)
        return {
            "platform": "macos" if sys.platform == "darwin" else ("windows" if os.name == "nt" else "linux"),
            "runningEditors": running,
            "totalCacheBytes": total_cache,
            "projects": all_items,
            "issues": all_issues,
            "scannedAt": _now_iso(),
        }

    def clean_paths(self, editor: str, paths: list[str], permanently: bool = False) -> dict[str, Any]:
        running = detect_running_editors()
        if editor in running and running[editor]:
            label_map = {"fcp": "Final Cut Pro", "premiere": "Adobe Premiere Pro", "jianying": "剪映专业版"}
            raise RuntimeError(f"检测到 {label_map.get(editor, editor)} 正在运行，请先完全退出后再清理缓存。")

        removed_bytes = 0
        removed_count = 0
        skipped: list[str] = []
        history = self.get_history()

        for raw in paths:
            target = Path(raw).expanduser().resolve()
            if not target.exists():
                continue
            if not is_whitelisted_cache_path(target):
                skipped.append(f"不在安全缓存白名单内，已拒绝删除：{target}")
                continue
            sz, safe, err = _dir_size_and_safe(target)
            if not safe:
                skipped.append(err or f"目录安全校验未通过：{target}")
                continue
            try:
                if permanently:
                    shutil.rmtree(target)
                    state = "已永久删除"
                else:
                    send2trash(str(target))
                    state = "已移入废纸篓"
                removed_bytes += sz
                removed_count += 1
                history.insert(0, {
                    "id": str(uuid.uuid4()),
                    "date": _now_iso(),
                    "editor": editor,
                    "original": str(target),
                    "bytes": sz,
                    "state": state,
                    "detail": "",
                })
            except OSError as exc:
                skipped.append(f"清理失败 {target.name}：{exc}")

        self._save_history(history[:500])
        return {
            "removedCount": removed_count,
            "removedBytes": removed_bytes,
            "permanently": permanently,
            "skipped": skipped,
        }

    def get_history(self) -> list[dict[str, Any]]:
        if not self.history_path.exists():
            return []
        try:
            data = json.loads(self.history_path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def _save_history(self, records: list[dict[str, Any]]) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.history_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.history_path)
