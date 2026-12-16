"""Brand Kit (品牌规范 / 固定件) management for local folders and future team NAS.

Stores brand color swatches, font guidelines, and per-asset notes in a portable
`<root>/brand-kit.json` using relative paths so macOS and Windows team members
can share the exact same Brand Kit folder over a local drive, cloud sync, or NAS.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import struct
import subprocess
import threading
from pathlib import Path
from typing import Any

MANIFEST_NAME = "brand-kit.json"

DEFAULT_SUBFOLDERS: list[tuple[str, str]] = [
    ("01_片头片尾", "video"),
    ("02_公司Logo", "logo"),
    ("03_安全框与角标", "overlay"),
    ("04_调色LUT与模板", "template"),
    ("05_规范字体", "font"),
]

DEFAULT_COLORS: list[dict[str, str]] = [
    {"id": "c-primary-red", "name": "品牌主红", "hex": "#FF2A3C", "note": "主标题 / 强调标签 / 品牌高光"},
    {"id": "c-deep-red", "name": "深焰红", "hex": "#DB172E", "note": "渐变起点 / 按钮底色"},
    {"id": "c-carbon-black", "name": "碳纤维黑", "hex": "#09090B", "note": "主背景 / 暗色底板"},
    {"id": "c-pure-white", "name": "纯白文字", "hex": "#FFFFFF", "note": "深色底反白 Logo / 正文字幕"},
    {"id": "c-gold-yellow", "name": "亮金黄", "hex": "#FACC15", "note": "重点提示 / 角标高亮"},
]

VIDEO_EXTS = {".mp4", ".mov", ".webm", ".mkv", ".m4v", ".avi"}
BROWSER_VIDEO_EXTS = {".mp4", ".webm", ".m4v", ".mov"}
IMAGE_EXTS = {".png", ".svg", ".jpg", ".jpeg", ".webp", ".gif"}
VECTOR_DESIGN_EXTS = {".ai", ".eps", ".psd", ".pdf"}
FONT_EXTS = {".ttf", ".otf", ".ttc", ".woff", ".woff2"}
LUT_TEMPLATE_EXTS = {".cube", ".3dl", ".look", ".mogrt", ".prproj", ".fcpxml", ".aep", ".drp", ".zip"}

ALL_TRACKED_EXTS = VIDEO_EXTS | IMAGE_EXTS | VECTOR_DESIGN_EXTS | FONT_EXTS | LUT_TEMPLATE_EXTS

SKIP_DIRS = {"__MACOSX", ".git", ".Trashes", "$RECYCLE.BIN", "System Volume Information"}


def _default_manifest() -> dict[str, Any]:
    return {
        "schemaVersion": 1,
        "brandName": "团队品牌规范库",
        "colors": [dict(c) for c in DEFAULT_COLORS],
        "fontGuidelines": "建议团队统一安装 05_规范字体 目录中的商用字体，避免 Mac 与 Windows 互传 PR 工程时出现缺字错位。",
        "usageNotes": "本目录既可放在本地，也可直接迁移至团队 NAS / 网盘同步目录；所有成员绑定同一路径即可同步最新 Logo、片尾与品牌色。",
        "assetNotes": {},
    }


def _hex_to_rgb_text(hex_str: str) -> str:
    h = (hex_str or "").strip().lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    if len(h) != 6 or not re.fullmatch(r"[0-9a-fA-F]{6}", h):
        return ""
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"rgb({r}, {g}, {b})"


def _normalize_hex(hex_str: str) -> str:
    h = (hex_str or "").strip().lstrip("#")
    if len(h) == 3 and re.fullmatch(r"[0-9a-fA-F]{3}", h):
        h = "".join(ch * 2 for ch in h)
    if len(h) == 6 and re.fullmatch(r"[0-9a-fA-F]{6}", h):
        return "#" + h.upper()
    return "#FF2A3C"


def _classify_aspect(w: int, h: int) -> str:
    if not w or not h:
        return "未知"
    ratio = w / h
    if abs(ratio - (16 / 9)) <= 0.14 or ratio >= 1.55:
        return "16:9 横屏"
    if abs(ratio - (9 / 16)) <= 0.10 or ratio <= 0.65:
        return "9:16 竖屏"
    if abs(ratio - 1.0) <= 0.08:
        return "1:1 方形"
    if abs(ratio - 0.8) <= 0.08:
        return "4:5 竖版"
    return f"{w}×{h}"


def _probe_image_dims(path: Path) -> tuple[int, int]:
    ext = path.suffix.lower()
    try:
        with path.open("rb") as f:
            head = f.read(4096)
        if ext == ".png" and len(head) >= 24 and head[:8] == b"\x89PNG\r\n\x1a\n":
            w, h = struct.unpack(">II", head[16:24])
            return int(w), int(h)
        if ext == ".gif" and len(head) >= 10 and head[:6] in (b"GIF87a", b"GIF89a"):
            w, h = struct.unpack("<HH", head[6:10])
            return int(w), int(h)
        if ext == ".webp" and len(head) >= 30 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
            chunk = head[12:16]
            if chunk == b"VP8X" and len(head) >= 30:
                w = 1 + int.from_bytes(head[24:27], "little")
                h = 1 + int.from_bytes(head[27:30], "little")
                return w, h
            if chunk == b"VP8 " and len(head) >= 30:
                w = struct.unpack("<H", head[26:28])[0] & 0x3FFF
                h = struct.unpack("<H", head[28:30])[0] & 0x3FFF
                return int(w), int(h)
            if chunk == b"VP8L" and len(head) >= 25:
                bits = struct.unpack("<I", head[21:25])[0]
                return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
        if ext in (".jpg", ".jpeg") and head[:2] == b"\xff\xd8":
            with path.open("rb") as f:
                f.read(2)
                while True:
                    marker_byte = f.read(1)
                    if not marker_byte:
                        break
                    while marker_byte == b"\xff":
                        marker_byte = f.read(1)
                    if not marker_byte:
                        break
                    m = marker_byte[0]
                    if m in (0xD8, 0xD9, 0x01) or (0xD0 <= m <= 0xD7):
                        continue
                    seg_len_b = f.read(2)
                    if len(seg_len_b) < 2:
                        break
                    seg_len = struct.unpack(">H", seg_len_b)[0]
                    if m in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                        sof = f.read(5)
                        if len(sof) == 5:
                            h, w = struct.unpack(">HH", sof[1:5])
                            return int(w), int(h)
                        break
                    f.seek(max(0, seg_len - 2), os.SEEK_CUR)
        if ext == ".svg":
            text = head.decode("utf-8", errors="ignore")
            vb = re.search(r'viewBox\s*=\s*["\']\s*[\d.-]+\s+[\d.-]+\s+([\d.]+)\s+([\d.]+)', text, re.I)
            if vb:
                return int(round(float(vb.group(1)))), int(round(float(vb.group(2))))
            wm = re.search(r'\bwidth\s*=\s*["\']([\d.]+)', text, re.I)
            hm = re.search(r'\bheight\s*=\s*["\']([\d.]+)', text, re.I)
            if wm and hm:
                return int(round(float(wm.group(1)))), int(round(float(hm.group(1))))
    except Exception:
        pass
    return 0, 0


def _infer_category(rel_posix: str, ext: str) -> str:
    low = rel_posix.lower()
    if ext in FONT_EXTS or any(k in low for k in ("字体", "font")):
        if ext in FONT_EXTS:
            return "font"
    if ext in VIDEO_EXTS:
        return "video"
    if ext in LUT_TEMPLATE_EXTS:
        return "template"
    if any(k in low for k in ("安全框", "safe", "遮罩", "overlay", "lut", "模板", "template", "角标", "watermark")):
        return "overlay"
    if any(k in low for k in ("logo", "标志", "图标", "vi", "品牌")):
        return "logo"
    if ext in IMAGE_EXTS or ext in VECTOR_DESIGN_EXTS:
        return "logo"
    return "overlay"


class BrandKitService:
    """Scans, caches, and updates a portable Brand Kit directory."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._video_probe_cache: dict[tuple[str, int, int], dict[str, Any]] = {}

    def _probe_video(self, path: Path, size: int, mtime_ns: int) -> dict[str, Any]:
        key = (str(path), size, mtime_ns)
        with self._lock:
            cached = self._video_probe_cache.get(key)
            if cached is not None:
                return dict(cached)

        info: dict[str, Any] = {
            "width": 0,
            "height": 0,
            "fps": None,
            "duration": None,
            "codec": "",
            "hasAlpha": False,
            "aspect": "未知",
        }
        try:
            from medialink.worker import ffmpeg_path
            ffmpeg = ffmpeg_path()
            kwargs: dict[str, Any] = dict(stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
            if os.name == "nt":
                kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            proc = subprocess.run([ffmpeg, "-hide_banner", "-i", str(path)], timeout=5, **kwargs)
            stderr = proc.stderr or ""

            dur_m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", stderr)
            if dur_m:
                info["duration"] = round(int(dur_m.group(1)) * 3600 + int(dur_m.group(2)) * 60 + float(dur_m.group(3)), 2)

            for line in stderr.splitlines():
                if "Video:" not in line:
                    continue
                codec_m = re.search(r"Video:\s*([a-zA-Z0-9_]+)", line)
                if codec_m:
                    info["codec"] = codec_m.group(1).upper()
                dim_m = re.search(r",\s*(\d{2,5})x(\d{2,5})(?:\s|,|\[)", line)
                if dim_m:
                    info["width"] = int(dim_m.group(1))
                    info["height"] = int(dim_m.group(2))
                    info["aspect"] = _classify_aspect(info["width"], info["height"])
                fps_m = re.search(r",\s*(\d+(?:\.\d+)?)\s*fps\b", line)
                if fps_m:
                    fps_val = float(fps_m.group(1))
                    info["fps"] = int(round(fps_val)) if abs(fps_val - round(fps_val)) < 0.05 else round(fps_val, 2)
                low_line = line.lower()
                if any(tok in low_line for tok in ("yuva", "rgba", "bgra", "argb", "abgr", "gbrap", "4444", "qtrle")):
                    info["hasAlpha"] = True
                break
        except Exception:
            pass

        with self._lock:
            self._video_probe_cache[key] = dict(info)
        return info

    def load_manifest(self, root: Path) -> dict[str, Any]:
        mf = root / MANIFEST_NAME
        base = _default_manifest()
        if not mf.is_file():
            return base
        try:
            raw = json.loads(mf.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                base.update(raw)
        except (OSError, ValueError):
            pass
        # Normalize color entries
        clean_colors: list[dict[str, str]] = []
        for idx, c in enumerate(base.get("colors") or []):
            if not isinstance(c, dict):
                continue
            hx = _normalize_hex(str(c.get("hex") or "#FF2A3C"))
            clean_colors.append({
                "id": str(c.get("id") or f"c-{idx}"),
                "name": str(c.get("name") or f"颜色 {idx + 1}").strip()[:40],
                "hex": hx,
                "rgb": _hex_to_rgb_text(hx),
                "note": str(c.get("note") or "").strip()[:120],
            })
        base["colors"] = clean_colors
        if not isinstance(base.get("assetNotes"), dict):
            base["assetNotes"] = {}
        return base

    def save_manifest(self, root_str: str, patch: dict[str, Any]) -> dict[str, Any]:
        root = Path(root_str).expanduser().resolve()
        if not root.is_dir():
            raise ValueError("品牌规范目录不存在，请先绑定有效目录")
        current = self.load_manifest(root)
        for key in ("brandName", "fontGuidelines", "usageNotes"):
            if key in patch and isinstance(patch[key], str):
                current[key] = patch[key].strip()
        if "colors" in patch and isinstance(patch["colors"], list):
            clean_colors = []
            for idx, c in enumerate(patch["colors"][:40]):
                if not isinstance(c, dict):
                    continue
                hx = _normalize_hex(str(c.get("hex") or "#FF2A3C"))
                clean_colors.append({
                    "id": str(c.get("id") or f"color-{idx}"),
                    "name": str(c.get("name") or f"色卡 {idx + 1}").strip()[:40],
                    "hex": hx,
                    "rgb": _hex_to_rgb_text(hx),
                    "note": str(c.get("note") or "").strip()[:120],
                })
            current["colors"] = clean_colors
        if "assetNotes" in patch and isinstance(patch["assetNotes"], dict):
            notes = dict(current.get("assetNotes") or {})
            for k, v in patch["assetNotes"].items():
                rel = str(k).replace("\\", "/").strip("/")
                if not rel:
                    continue
                text = str(v or "").strip()[:240]
                if text:
                    notes[rel] = text
                else:
                    notes.pop(rel, None)
            current["assetNotes"] = notes

        mf = root / MANIFEST_NAME
        tmp = mf.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, mf)
        return self.load_manifest(root)

    def init_default_structure(self, root_str: str) -> dict[str, Any]:
        root = Path(root_str).expanduser().resolve()
        root.mkdir(parents=True, exist_ok=True)
        created: list[str] = []
        for folder_name, _ in DEFAULT_SUBFOLDERS:
            sub = root / folder_name
            if not sub.exists():
                sub.mkdir(parents=True, exist_ok=True)
                created.append(folder_name)
        mf = root / MANIFEST_NAME
        if not mf.exists():
            self.save_manifest(str(root), {})
        return {"root": str(root), "createdFolders": created}

    def import_assets(self, root_str: str, target_subfolder: str, source_paths: list[str]) -> dict[str, Any]:
        root = Path(root_str).expanduser().resolve()
        if not root.is_dir():
            raise ValueError("请先绑定品牌规范目录")
        clean_sub = target_subfolder.replace("\\", "/").strip("/")
        if not clean_sub or ".." in Path(clean_sub).parts:
            raise ValueError("目标子目录名称不合法")
        dest_dir = (root / clean_sub).resolve()
        try:
            dest_dir.relative_to(root)
        except ValueError as exc:
            raise ValueError("目标目录超出品牌规范根目录范围") from exc
        dest_dir.mkdir(parents=True, exist_ok=True)

        imported: list[str] = []
        for raw in source_paths[:100]:
            src = Path(raw).expanduser().resolve()
            if not src.is_file():
                continue
            dest = dest_dir / src.name
            idx = 1
            while dest.exists():
                dest = dest_dir / f"{src.stem}_{idx}{src.suffix}"
                idx += 1
            shutil.copy2(src, dest)
            imported.append(str(dest))
        return {"imported": imported, "count": len(imported), "targetDir": str(dest_dir)}

    def scan(self, root_str: str) -> dict[str, Any]:
        if not root_str or not str(root_str).strip():
            return {
                "configured": False,
                "exists": False,
                "root": "",
                "manifest": _default_manifest(),
                "assets": [],
                "subfolders": [name for name, _ in DEFAULT_SUBFOLDERS],
                "counts": {"all": 0, "video": 0, "logo": 0, "overlay": 0, "template": 0, "font": 0},
            }

        root = Path(root_str).expanduser().resolve()
        if not root.is_dir():
            return {
                "configured": True,
                "exists": False,
                "root": str(root),
                "manifest": _default_manifest(),
                "assets": [],
                "subfolders": [name for name, _ in DEFAULT_SUBFOLDERS],
                "counts": {"all": 0, "video": 0, "logo": 0, "overlay": 0, "template": 0, "font": 0},
            }

        manifest = self.load_manifest(root)
        notes_map = manifest.get("assetNotes") or {}
        assets: list[dict[str, Any]] = []
        subfolders: list[str] = []

        try:
            for child in sorted(root.iterdir(), key=lambda p: p.name.lower()):
                if child.is_dir() and not child.name.startswith(".") and child.name not in SKIP_DIRS:
                    subfolders.append(child.name)
        except OSError:
            pass
        if not subfolders:
            subfolders = [name for name, _ in DEFAULT_SUBFOLDERS]

        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d not in SKIP_DIRS)
            for fname in sorted(filenames):
                if fname.startswith(".") or fname == MANIFEST_NAME:
                    continue
                fpath = Path(dirpath) / fname
                ext = fpath.suffix.lower()
                if ext not in ALL_TRACKED_EXTS:
                    continue
                try:
                    st = fpath.stat()
                except OSError:
                    continue
                rel_posix = fpath.relative_to(root).as_posix()
                rel_folder = fpath.parent.relative_to(root).as_posix()
                if rel_folder == ".":
                    rel_folder = ""
                category = _infer_category(rel_posix, ext)

                item: dict[str, Any] = {
                    "id": rel_posix,
                    "name": fpath.stem,
                    "fileName": fname,
                    "ext": ext.lstrip(".").upper(),
                    "path": str(fpath),
                    "relativePath": rel_posix,
                    "relativeFolder": rel_folder,
                    "category": category,
                    "sizeBytes": st.st_size,
                    "modifiedAt": st.st_mtime,
                    "note": str(notes_map.get(rel_posix) or ""),
                    "previewKind": "none",
                    "width": 0,
                    "height": 0,
                    "aspect": "",
                    "fps": None,
                    "duration": None,
                    "codec": "",
                    "hasAlpha": ext in {".png", ".svg", ".webp", ".gif"},
                }

                if ext in VIDEO_EXTS:
                    vinfo = self._probe_video(fpath, st.st_size, st.st_mtime_ns)
                    item.update(vinfo)
                    item["previewKind"] = "video" if ext in BROWSER_VIDEO_EXTS else "video_file"
                elif ext in IMAGE_EXTS:
                    w, h = _probe_image_dims(fpath)
                    item["width"] = w
                    item["height"] = h
                    item["aspect"] = _classify_aspect(w, h) if (w and h) else ""
                    item["previewKind"] = "image"
                elif ext in VECTOR_DESIGN_EXTS:
                    item["previewKind"] = "vector"
                elif ext in FONT_EXTS:
                    item["previewKind"] = "font"
                elif ext in LUT_TEMPLATE_EXTS:
                    item["previewKind"] = "template"

                assets.append(item)

        counts = {
            "all": len(assets),
            "video": sum(1 for a in assets if a["category"] == "video"),
            "logo": sum(1 for a in assets if a["category"] == "logo"),
            "overlay": sum(1 for a in assets if a["category"] in ("overlay", "template")),
            "template": sum(1 for a in assets if a["category"] == "template"),
            "font": sum(1 for a in assets if a["category"] == "font"),
        }
        return {
            "configured": True,
            "exists": True,
            "root": str(root),
            "manifest": manifest,
            "assets": assets,
            "subfolders": subfolders,
            "counts": counts,
        }
