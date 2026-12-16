"""Cross-platform Sound FX library with preserved multi-level folder tree,
smart Chinese category mapping, Pinyin search, and fast waveform extraction.
"""

from __future__ import annotations

import os
import re
import struct
import subprocess
import sys
import wave
from functools import lru_cache
from pathlib import Path
from typing import Any

from mutagen import File as MutagenFile
from pypinyin import Style, lazy_pinyin

from .sound_translator import has_chinese, translate_folder_label, translate_sound_name

AUDIO_EXTENSIONS = {".wav", ".mp3", ".aif", ".aiff", ".m4a", ".flac", ".aac", ".caf", ".ogg"}
APPLE_FCP_SOUNDS_ROOT = Path("/Library/Audio/Apple Loops/Apple/Final Cut Pro Sound Effects")

APPLE_CATEGORIES = {
    "Ambience": "环境氛围",
    "Animals": "动物",
    "Explosions": "爆炸",
    "Foley": "动作拟音",
    "Impacts & Crashes": "撞击碰撞",
    "Mech:Tech": "机械科技",
    "Misc.": "其他",
    "Motions & Transitions": "动效转场",
    "People": "人物",
    "Sci-Fi": "科幻",
    "Sports & Leisure": "运动休闲",
    "Transportation": "交通运输",
    "Weapons": "武器",
    "Work:Home": "工作生活",
}

FOLDER_CATEGORY_RULES: list[tuple[tuple[str, ...], str]] = [
    (("whoosh", "swoosh", "transition", "riser", "sweep", "whip", "flyby", "pass by", "转场", "呼啸"), "动效转场"),
    (("click", "button", "ui", "interface", "menu", "switch", "toggle", "type", "keyboard", "mouse", "点击", "按键"), "点击按键"),
    (("glitch", "cyber", "digital", "sci-fi", "scifi", "laser", "robot", "tech", "data", "electronic", "strobe", "故障", "赛博", "科技"), "科技故障"),
    (("impact", "hit", "crash", "slam", "punch", "explosion", "boom", "smash", "撞击", "重击", "爆炸"), "撞击碰撞"),
    (("bass", "subdrop", "sub drop", "low", "drop", "低音", "重低"), "低音重低"),
    (("percussion", "stomp", "drum", "clap", "snap", "beat", "打击", "鼓点"), "打击鼓点"),
    (("ambient", "ambience", "atmosphere", "drone", "pad", "room", "环境", "氛围"), "环境氛围"),
    (("nature", "rain", "wind", "water", "ocean", "bird", "forest", "thunder", "fire", "自然"), "自然环境"),
    (("bubble", "liquid", "splash", "pop", "气泡", "水声"), "气泡水声"),
    (("notification", "alert", "bell", "chime", "ding", "ping", "beep", "提示", "铃声"), "提示音效"),
    (("cinematic", "trailer", "epic", "braam", "tension", "horror", "电影", "史诗"), "电影质感"),
    (("cartoon", "comic", "funny", "boing", "comedy", "卡通", "搞笑"), "卡通趣味"),
    (("game", "8bit", "8-bit", "retro", "coin", "powerup", "arcade", "游戏"), "游戏音效"),
    (("corporate", "business", "simple", "minimal", "clean", "商务", "极简"), "商务极简"),
    (("aggressive", "rock", "metal", "distortion", "激进", "摇滚"), "激进摇滚"),
    (("foley", "footstep", "door", "glass", "cloth", "paper", "wood", "拟音"), "动作拟音"),
]

FILENAME_LEXICON: list[tuple[str, str, list[str]]] = [
    ("whoosh", "呼啸掠过", ["转场", "划过"]),
    ("swoosh", "快速掠过", ["转场", "划过"]),
    ("transition", "转场音效", ["转场", "动效"]),
    ("riser", "渐强上升", ["铺垫", "转场"]),
    ("impact", "重击撞击", ["冲击", "打击"]),
    ("click", "点击按键", ["按钮", "鼠标", "界面"]),
    ("glitch", "故障电流", ["科技", "赛博"]),
    ("bubble", "气泡水滴", ["液体", "冒泡"]),
    ("notification", "消息提示", ["提示", "铃声"]),
    ("door", "门声", ["开门", "关门"]),
    ("footstep", "脚步声", ["行走", "拟音"]),
    ("camera", "相机快门", ["拍照", "快门"]),
    ("shutter", "相机快门", ["拍照", "快门"]),
    ("bell", "铃声", ["提示", "钟声"]),
    ("boom", "低沉轰鸣", ["重低音", "冲击"]),
    ("subdrop", "低频下潜", ["重低音", "冲击"]),
    ("stomp", "踩踏重拍", ["打击", "节奏"]),
    ("ambient", "氛围铺底", ["环境", "空间"]),
    ("rain", "雨声", ["自然", "下雨"]),
    ("wind", "风声", ["自然", "环境"]),
]


def _natural_sort_key(text: str) -> list[Any]:
    return [int(tok) if tok.isdigit() else tok.lower() for tok in re.split(r"(\d+)", text)]


def _pinyin_tokens(text: str) -> str:
    if not text:
        return ""
    full = "".join(lazy_pinyin(text, style=Style.NORMAL))
    initials = "".join(lazy_pinyin(text, style=Style.FIRST_LETTER))
    return f"{text.lower()} {full.lower()} {initials.lower()}"


def _resolve_category(rel_folders: list[str]) -> str:
    for seg in reversed(rel_folders):
        if seg in APPLE_CATEGORIES:
            return APPLE_CATEGORIES[seg]
    for seg in reversed(rel_folders):
        low = seg.lower()
        for keywords, cat in FOLDER_CATEGORY_RULES:
            if any(k in low for k in keywords):
                return cat
    if rel_folders:
        cleaned = re.sub(r"^\d+[\.\-_\s]+", "", rel_folders[-1]).strip()
        return cleaned or rel_folders[-1]
    return "自定义音效"


def _describe_sound(stem: str, rel_folders: list[str]) -> tuple[str, str, list[str], bool]:
    category = _resolve_category(rel_folders)
    translated, was_translated = translate_sound_name(stem)
    low = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", stem.lower())
    tags = [category]
    for kw, cn, extra in FILENAME_LEXICON:
        if kw in low:
            for t in [cn, *extra]:
                if t not in tags:
                    tags.append(t)
    return translated, category, tags, was_translated


def _probe_caf_brief(path: Path) -> tuple[float | None, int | None, int | None]:
    """Fast pure-Python Apple Core Audio Format (.caf) header prober."""
    try:
        with path.open("rb") as f:
            if f.read(4) != b"caff":
                return None, None, None
            f.read(4)  # version + flags
            sr = 0.0
            ch = bpp = fpp = 0
            valid_frames = data_bytes = 0
            while True:
                hdr = f.read(12)
                if len(hdr) < 12:
                    break
                ctype, csize = struct.unpack(">4sq", hdr)
                if ctype == b"desc" and csize >= 32:
                    sr, _, _, bpp, fpp, ch, _ = struct.unpack(">d4sIIIII", f.read(32))
                    if csize > 32:
                        f.seek(csize - 32, os.SEEK_CUR)
                elif ctype == b"pakt" and csize >= 24:
                    _, valid_frames, _, _ = struct.unpack(">qqii", f.read(24))
                    if csize > 24:
                        f.seek(csize - 24, os.SEEK_CUR)
                elif ctype == b"data":
                    data_bytes = (csize - 4) if csize > 4 else max(0, path.stat().st_size - f.tell() - 4)
                    break
                else:
                    if csize < 0:
                        break
                    f.seek(csize, os.SEEK_CUR)
            if sr <= 0:
                return None, None, None
            frames = valid_frames if valid_frames > 0 else ((data_bytes // bpp) * fpp if (bpp > 0 and fpp > 0) else 0)
            dur = round(frames / sr, 2) if frames > 0 else None
            return dur, int(round(sr)), int(ch) if ch > 0 else None
    except Exception:
        return None, None, None


def _probe_audio_brief(path: Path) -> tuple[float | None, int | None, int | None]:
    ext = path.suffix.lower()
    if ext == ".caf":
        return _probe_caf_brief(path)
    try:
        audio = MutagenFile(path)
        if audio is not None and audio.info is not None:
            dur = getattr(audio.info, "length", None)
            sr = getattr(audio.info, "sample_rate", None)
            ch = getattr(audio.info, "channels", None)
            return (round(float(dur), 2) if dur else None, int(sr) if sr else None, int(ch) if ch else None)
    except Exception:
        pass
    if ext == ".wav":
        try:
            with wave.open(str(path), "rb") as w:
                frames = w.getnframes()
                rate = w.getframerate()
                return (round(frames / rate, 2) if rate else None, rate, w.getnchannels())
        except Exception:
            pass
    return None, None, None


class SoundLibraryService:
    def __init__(self) -> None:
        self._sounds: list[dict[str, Any]] = []
        self._folder_tree: list[dict[str, Any]] = []
        self._categories: list[str] = ["全部分类"]
        self._issues: list[str] = []
        self._indexed_roots: list[str] = []

    @staticmethod
    def apple_root_available() -> str | None:
        if sys.platform == "darwin" and APPLE_FCP_SOUNDS_ROOT.is_dir():
            return str(APPLE_FCP_SOUNDS_ROOT)
        return None

    def index_roots(self, roots: list[str], overrides: dict[str, Any] | None = None) -> dict[str, Any]:
        overrides = overrides or {}
        normalized_roots: list[Path] = []
        seen_roots: set[str] = set()
        issues: list[str] = []

        for r in roots:
            p = Path(r).expanduser()
            if not p.exists() or not p.is_dir() or p.is_symlink():
                issues.append(f"无法访问音效目录：{r}")
                continue
            rp = str(p.resolve())
            if rp not in seen_roots:
                seen_roots.add(rp)
                normalized_roots.append(p.resolve())

        sounds_by_id: dict[str, dict[str, Any]] = {}
        root_builders: dict[str, dict[str, Any]] = {}

        for root in normalized_roots:
            rkey = str(root)
            rname = "Final Cut 内置音效" if rkey == str(APPLE_FCP_SOUNDS_ROOT) else root.name
            root_builders[rkey] = {"id": rkey, "name": rname, "directCount": 0, "children": {}}

        for root in normalized_roots:
            rkey = str(root)
            for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
                dirnames[:] = sorted([d for d in dirnames if not d.startswith(".") and d != "__MACOSX"], key=_natural_sort_key)
                dp = Path(dirpath)
                if dp.is_symlink():
                    continue
                for fname in sorted(filenames, key=_natural_sort_key):
                    if fname.startswith(".") or fname.startswith("._"):
                        continue
                    fp = dp / fname
                    if fp.suffix.lower() not in AUDIO_EXTENSIONS or fp.is_symlink():
                        continue
                    fid = str(fp.resolve())
                    if fid in sounds_by_id:
                        continue
                    try:
                        size = fp.stat().st_size
                    except OSError:
                        continue

                    rel_dir = dp.relative_to(root)
                    rel_parts = list(rel_dir.parts) if str(rel_dir) != "." else []
                    rel_label = "/".join(rel_parts)
                    title, category, tags, auto_translated = _describe_sound(fp.stem, rel_parts)
                    dur, sr, ch = _probe_audio_brief(fp)
                    custom = overrides.get(fid) if isinstance(overrides, dict) else None
                    custom_title = (custom or {}).get("title") or ""
                    custom_tags = (custom or {}).get("tags") or ""
                    display_title = custom_title.strip() or title

                    search_text = _pinyin_tokens(
                        " ".join([display_title, fp.stem, category, " ".join(rel_parts), " ".join(tags), custom_tags])
                    )

                    sounds_by_id[fid] = {
                        "id": fid,
                        "path": fid,
                        "root": rkey,
                        "parentDir": str(dp.resolve()),
                        "relativeFolder": rel_label,
                        "immediateFolder": rel_parts[-1] if rel_parts else "",
                        "originalName": fp.stem,
                        "title": display_title,
                        "autoTranslated": auto_translated and not bool(custom_title.strip()),
                        "category": category,
                        "tags": tags,
                        "bytes": size,
                        "duration": dur,
                        "sampleRate": sr,
                        "channels": ch,
                        "ext": fp.suffix.lstrip(".").upper(),
                        "searchDoc": search_text,
                    }

                    # Populate folder tree counts (with bilingual label for English folders)
                    curr = root_builders[rkey]
                    running = root
                    for seg in rel_parts:
                        running = running / seg
                        skey = str(running.resolve())
                        if skey not in curr["children"]:
                            curr["children"][skey] = {
                                "id": skey,
                                "name": translate_folder_label(seg),
                                "rawName": seg,
                                "directCount": 0,
                                "children": {},
                            }
                        curr = curr["children"][skey]
                    curr["directCount"] += 1

                    if len(sounds_by_id) >= 50000:
                        issues.append("已达到 50,000 条音效索引上限。")
                        break

        def freeze(node: dict[str, Any]) -> dict[str, Any]:
            kids = [freeze(c) for c in node["children"].values()]
            kids.sort(key=lambda x: _natural_sort_key(x["name"]))
            total = node["directCount"] + sum(k["count"] for k in kids)
            return {
                "id": node["id"],
                "name": node["name"],
                "rawName": node.get("rawName", node["name"]),
                "count": total,
                "directCount": node["directCount"],
                "children": kids,
            }

        tree = [freeze(b) for b in root_builders.values()]
        tree = [n for n in tree if n["count"] > 0]

        sounds = sorted(sounds_by_id.values(), key=lambda x: _natural_sort_key(x["originalName"]))
        categories = ["全部分类"] + sorted({s["category"] for s in sounds}, key=_natural_sort_key)

        self._sounds = sounds
        self._folder_tree = tree
        self._categories = categories
        self._issues = issues
        self._indexed_roots = [str(r) for r in normalized_roots]

        return self.snapshot()

    def snapshot(self) -> dict[str, Any]:
        return {
            "total": len(self._sounds),
            "categories": self._categories,
            "folderTree": self._folder_tree,
            "issues": self._issues,
            "indexedRoots": self._indexed_roots,
        }

    def query(
        self,
        q: str = "",
        category: str = "全部分类",
        source: str = "全部来源",
        folder: str = "",
        include_subfolders: bool = True,
        filter_mode: str = "全部音效",
        sort_by: str = "名称",
        favorites: set[str] | None = None,
        recents: list[str] | None = None,
        limit: int = 1200,
    ) -> dict[str, Any]:
        favs = favorites or set()
        rec_order = {sid: idx for idx, sid in enumerate(recents or [])}
        tokens = [t.lower() for t in q.strip().split() if t.strip()]
        norm_folder = str(Path(folder).resolve()) if folder else ""
        norm_source = str(Path(source).resolve()) if source and source != "全部来源" else ""

        matched: list[dict[str, Any]] = []
        for s in self._sounds:
            if filter_mode == "我的收藏" and s["id"] not in favs:
                continue
            if filter_mode == "最近试听" and s["id"] not in rec_order:
                continue
            if category and category != "全部分类" and s["category"] != category:
                continue
            if norm_source and s["root"] != norm_source:
                continue
            if norm_folder:
                pdir = s["parentDir"]
                if include_subfolders:
                    if pdir != norm_folder and not pdir.startswith(norm_folder + os.sep):
                        continue
                else:
                    if pdir != norm_folder:
                        continue
            if tokens and not all(tok in s["searchDoc"] for tok in tokens):
                continue
            matched.append(s)

        if filter_mode == "最近试听":
            matched.sort(key=lambda x: rec_order.get(x["id"], 999999))
        elif sort_by == "时长由短到长":
            matched.sort(key=lambda x: (x["duration"] is None, x["duration"] or 0.0))
        elif sort_by == "时长由长到短":
            matched.sort(key=lambda x: (x["duration"] is None, -(x["duration"] or 0.0)))
        elif sort_by == "文件大小":
            matched.sort(key=lambda x: -x["bytes"])
        else:
            matched.sort(key=lambda x: _natural_sort_key(x["originalName"]))

        items_out = [
            {k: v for k, v in item.items() if k != "searchDoc"}
            for item in matched[:limit]
        ]
        return {
            "total": len(self._sounds),
            "matched": len(matched),
            "items": items_out,
        }

    def is_known_audio(self, path: str) -> bool:
        norm = str(Path(path).resolve())
        return any(s["id"] == norm for s in self._sounds)

    @staticmethod
    @lru_cache(maxsize=256)
    def extract_waveform(file_path: str, bins: int = 80) -> list[float]:
        """Extract normalized amplitude peaks [0..1] for fast waveform rendering."""
        path = Path(file_path)
        if not path.is_file():
            return []

        # Fast zero-process path for standard PCM WAV
        if path.suffix.lower() == ".wav":
            try:
                with wave.open(str(path), "rb") as w:
                    nframes = w.getnframes()
                    sampwidth = w.getsampwidth()
                    nch = w.getnchannels()
                    if nframes > 0 and sampwidth in (1, 2, 3, 4):
                        peaks: list[float] = []
                        chunk_frames = min(1024, max(1, nframes // max(1, bins)))
                        for i in range(bins):
                            pos = int((nframes - 1) * i / max(1, bins))
                            w.setpos(min(pos, max(0, nframes - 1)))
                            raw = w.readframes(chunk_frames)
                            peaks.append(_pcm_peak(raw, sampwidth, nch))
                        return peaks
            except Exception:
                pass

        # Fallback via bundled FFmpeg decoding to mono 8kHz s16le PCM
        try:
            from medialink.worker import ffmpeg_path
            ffmpeg = ffmpeg_path()
            kwargs: dict[str, Any] = dict(stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            if os.name == "nt":
                kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            proc = subprocess.run(
                [ffmpeg, "-hide_banner", "-loglevel", "error", "-i", str(path), "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                timeout=8,
                **kwargs,
            )
            pcm = proc.stdout
            if proc.returncode != 0 or not pcm or len(pcm) < 4:
                return []
            total_samples = len(pcm) // 2
            step = max(1, total_samples // bins)
            peaks = []
            for i in range(bins):
                start = i * step
                end = min(total_samples, start + step)
                if start >= total_samples:
                    peaks.append(0.05)
                    continue
                sample_slice = pcm[start * 2 : end * 2]
                count = len(sample_slice) // 2
                if count <= 0:
                    peaks.append(0.05)
                    continue
                # Stride inside bucket for speed on long tracks
                stride = max(1, count // 64)
                mx = 0
                for idx in range(0, count, stride):
                    val = abs(struct.unpack_from("<h", sample_slice, idx * 2)[0])
                    if val > mx:
                        mx = val
                peaks.append(round(min(1.0, mx / 32768.0), 3))
            return peaks
        except Exception:
            return []


def _pcm_peak(raw: bytes, sampwidth: int, nch: int) -> float:
    if not raw:
        return 0.0
    frame_size = sampwidth * max(1, nch)
    total_frames = len(raw) // frame_size
    if total_frames <= 0:
        return 0.0
    stride = max(1, total_frames // 48)
    peak = 0.0
    for f in range(0, total_frames, stride):
        offset = f * frame_size
        if sampwidth == 2:
            v = abs(struct.unpack_from("<h", raw, offset)[0]) / 32768.0
        elif sampwidth == 1:
            v = abs(raw[offset] - 128) / 128.0
        elif sampwidth == 3:
            b0, b1, b2 = raw[offset], raw[offset + 1], raw[offset + 2]
            val = b0 | (b1 << 8) | (b2 << 16)
            if val & 0x800000:
                val -= 0x1000000
            v = abs(val) / 8388608.0
        else:
            v = abs(struct.unpack_from("<i", raw, offset)[0]) / 2147483648.0
        if v > peak:
            peak = v
    return round(min(1.0, peak), 3)
