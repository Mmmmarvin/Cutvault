"""Customizable Project Folder Tree Scaffolding (一键新建标准剪辑工程目录).

Allows editors and teams to define, edit, save, and share multiple directory
tree presets, optionally prefixing project names with the date and copying a
starter template file or folder (e.g. blank .prproj or Brand Kit outro folder).
"""

from __future__ import annotations

import os
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

DEFAULT_PROJECT_PRESETS: list[dict[str, Any]] = [
    {
        "id": "tvc-standard",
        "name": "商片 / TVC 标准工程",
        "description": "适合品牌广告、产品宣传片及多人协作（Mac/Win 互传 PR 工程不易脱机）",
        "folders": [
            "01_原始素材/A机",
            "01_原始素材/B机",
            "01_原始素材/录屏与补充",
            "02_音乐与音效/BGM",
            "02_音乐与音效/SFX",
            "03_品牌与包装/Logo与片尾",
            "03_品牌与包装/字幕与花字",
            "04_工程文件/PR",
            "04_工程文件/AE",
            "05_成片输出/审片版",
            "05_成片输出/终版交付",
        ],
    },
    {
        "id": "social-short",
        "name": "短视频 / 社媒快剪",
        "description": "适合抖音、小红书、B站、YouTube Shorts 高频日更项目",
        "folders": [
            "01_原片素材",
            "02_参考与下载素材",
            "03_音频_BGM与音效",
            "04_品牌包装与封面",
            "05_工程文件",
            "06_成品导出",
        ],
    },
    {
        "id": "minimal-solo",
        "name": "极简单人快剪",
        "description": "轻量四层结构，即开即剪",
        "folders": [
            "01_素材",
            "02_音频",
            "03_工程",
            "04_输出",
        ],
    },
]

_INVALID_SEGMENT_RE = re.compile(r'[<>:"|?*\x00-\x1f]')


def sanitize_project_name(raw_name: str) -> str:
    cleaned = _INVALID_SEGMENT_RE.sub("_", (raw_name or "").strip())
    cleaned = cleaned.replace("/", "_").replace("\\", "_").strip(". ")
    if not cleaned:
        raise ValueError("请输入有效的项目名称")
    return cleaned[:120]


def normalize_folder_lines(lines: list[str] | str) -> list[str]:
    """Validate and deduplicate relative folder paths (cross-platform safe)."""
    raw_list = lines.splitlines() if isinstance(lines, str) else list(lines or [])
    result: list[str] = []
    seen: set[str] = set()
    for line in raw_list:
        s = str(line or "").strip().replace("\\", "/")
        if not s or s.startswith("#"):
            continue
        # Strip visual tree connectors if someone pasted a pretty-printed tree
        s = re.sub(r"^[├└│─\s]+", "", s).strip("/")
        if not s:
            continue
        # Reject drive letters or traversal
        if re.match(r"^[a-zA-Z]:", s):
            raise ValueError(f"目录项不能使用绝对盘符路径：{s}")
        parts = [p.strip() for p in s.split("/") if p.strip()]
        clean_parts: list[str] = []
        for part in parts:
            if part in (".", ".."):
                raise ValueError(f"目录路径包含不允许的相对跳转：{s}")
            safe = _INVALID_SEGMENT_RE.sub("_", part).strip(". ")
            if not safe:
                raise ValueError(f"目录名称包含非法字符：{part}")
            clean_parts.append(safe)
        rel = "/".join(clean_parts)
        key = rel.lower()
        if key not in seen:
            seen.add(key)
            result.append(rel)
    if not result:
        raise ValueError("目录树至少需要包含 1 个有效子目录")
    return result[:200]


def build_final_project_name(project_name: str, date_prefix: str = "compact") -> str:
    clean = sanitize_project_name(project_name)
    now = datetime.now()
    if date_prefix == "compact":
        return f"{now.strftime('%Y%m%d')}_{clean}"
    if date_prefix == "dashed":
        return f"{now.strftime('%Y-%m-%d')}_{clean}"
    return clean


def create_project_scaffold(
    parent_dir: str,
    project_name: str,
    folder_lines: list[str] | str,
    date_prefix: str = "compact",
    starter_source: str = "",
    starter_target_subfolder: str = "",
) -> dict[str, Any]:
    parent = Path(parent_dir).expanduser().resolve()
    if not parent.is_dir():
        raise ValueError("保存位置不存在，请选择有效的磁盘文件夹")

    final_name = build_final_project_name(project_name, date_prefix)
    rel_folders = normalize_folder_lines(folder_lines)

    project_root = (parent / final_name).resolve()
    try:
        project_root.relative_to(parent)
    except ValueError as exc:
        raise ValueError("项目名称不合法") from exc

    existed_before = project_root.exists()
    project_root.mkdir(parents=True, exist_ok=True)

    created_folders: list[str] = []
    for rel in rel_folders:
        sub = (project_root / rel).resolve()
        try:
            sub.relative_to(project_root)
        except ValueError as exc:
            raise ValueError(f"子目录越界：{rel}") from exc
        if not sub.exists():
            sub.mkdir(parents=True, exist_ok=True)
            created_folders.append(rel)

    copied_items: list[str] = []
    if starter_source and starter_source.strip():
        src = Path(starter_source).expanduser().resolve()
        if not src.exists():
            raise ValueError(f"指定的启动模板不存在：{src}")
        target_base = project_root
        if starter_target_subfolder and starter_target_subfolder.strip():
            rel_target = normalize_folder_lines([starter_target_subfolder])[0]
            target_base = (project_root / rel_target).resolve()
            target_base.relative_to(project_root)
            target_base.mkdir(parents=True, exist_ok=True)

        if src.is_file():
            dest = target_base / src.name
            if not dest.exists():
                shutil.copy2(src, dest)
                copied_items.append(str(dest.relative_to(project_root).as_posix()))
        elif src.is_dir():
            for dirpath, _, filenames in os.walk(src):
                rel_d = Path(dirpath).relative_to(src)
                out_d = target_base / rel_d
                out_d.mkdir(parents=True, exist_ok=True)
                for fn in filenames:
                    if fn.startswith("."):
                        continue
                    s_file = Path(dirpath) / fn
                    d_file = out_d / fn
                    if not d_file.exists():
                        shutil.copy2(s_file, d_file)
                        copied_items.append(str(d_file.relative_to(project_root).as_posix()))

    return {
        "projectName": final_name,
        "projectRoot": str(project_root),
        "existedBefore": existed_before,
        "folderCount": len(rel_folders),
        "createdFolders": created_folders,
        "copiedItems": copied_items,
    }
