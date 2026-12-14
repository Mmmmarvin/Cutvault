"""Cross-platform PremiumBeat & local BGM metadata parser + bilingual tagger.

Uses mutagen to extract embedded ID3v2 / RIFF / Vorbis / MP4 tags including:
- TIT2 (title), TPE1 (artist), TALB/WCOM (website/source), TCON (genre hierarchy)
- TBPM (BPM), TSRC (ISRC), TXXX:Mood, TXXX:Audio Type
Supports automatic ZIP unpacking (via stdlib zipfile) on both macOS and Windows.
"""

from __future__ import annotations

import os
import re
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from mutagen import File as MutagenFile

SUPPORTED_BGM_EXTS = {".mp3", ".wav", ".aif", ".aiff", ".m4a", ".flac"}

TERM_DICTIONARY: dict[str, str] = {
    "sci-fi / future": "科幻未来",
    "sci-fi": "科幻",
    "future": "未来感",
    "futuristic": "未来科技",
    "aggressive": "激进热血",
    "action / sports": "动作运动",
    "action": "动作",
    "sports": "运动",
    "energetic": "高能活力",
    "upbeat": "欢快明朗",
    "uplifting": "积极向上",
    "epic": "史诗大气",
    "heroic": "英雄气概",
    "inspirational": "励志鼓舞",
    "inspiring": "励志鼓舞",
    "motivational": "热血激励",
    "happy": "开心愉悦",
    "cheerful": "轻松愉快",
    "fun": "趣味活泼",
    "playful": "俏皮灵动",
    "quirky": "古灵精怪",
    "comedy": "喜剧幽默",
    "confident": "自信稳健",
    "powerful": "力量感",
    "bold": "硬核醒目",
    "dramatic": "戏剧张力",
    "tense": "紧张压迫",
    "suspense": "悬疑紧张",
    "suspenseful": "悬疑紧张",
    "thriller": "惊悚悬疑",
    "dark": "暗黑深沉",
    "mysterious": "神秘莫测",
    "horror": "恐怖诡异",
    "sad": "悲伤低沉",
    "melancholic": "忧郁伤感",
    "emotional": "情感走心",
    "sentimental": "温情怀旧",
    "nostalgic": "复古怀旧",
    "romantic": "浪漫温柔",
    "warm": "温暖治愈",
    "peaceful": "宁静舒缓",
    "calm": "平静放松",
    "chill": "慵懒松弛",
    "relaxed": "轻松惬意",
    "dreamy": "梦幻空灵",
    "ethereal": "空灵氛围",
    "ambient": "氛围环境",
    "meditative": "冥想静谧",
    "hopeful": "充满希望",
    "optimistic": "乐观明快",
    "bright": "明亮通透",
    "fresh": "清新自然",
    "stylish": "时尚质感",
    "sophisticated": "高级精致",
    "luxury": "奢华高级",
    "groovy": "律动带感",
    "funky": "放克律动",
    "cool": "酷炫潮流",
    "edgy": "先锋锋利",
    "driving": "强推进感",
    "intense": "强烈紧凑",
    "adventure / discovery": "冒险探索",
    "adventure": "冒险探索",
    "discovery": "发现探索",
    "corporate": "商务科技",
    "business": "商业宣传",
    "technology": "前沿科技",
    "tech": "科技感",
    "travel": "旅行风光",
    "summer": "夏日阳光",
    "party": "派对狂欢",
    "celebration": "庆典欢呼",
    "holiday": "节日氛围",
    "cinematic": "电影质感",
    "trailer": "预告片震撼",
    "urban": "都市潮流",
    "minimal": "极简克制",
    "organic": "原声自然",
    "pop": "流行",
    "electro pop": "电子流行",
    "synth pop": "合成器流行",
    "indie pop": "独立流行",
    "dance pop": "舞曲流行",
    "future pop": "未来流行",
    "electronic": "电子音乐",
    "edm": "电子舞曲",
    "house": "浩室舞曲",
    "deep house": "深沉浩室",
    "future bass": "未来贝斯",
    "synthwave": "合成波复古",
    "retrowave": "复古电子",
    "cyberpunk": "赛博朋克",
    "techno": "科技舞曲",
    "trance": "迷幻电音",
    "dubstep": "回响贝斯",
    "drum and bass": "鼓打贝斯",
    "trap": "陷阱节奏",
    "hip hop": "嘻哈说唱",
    "hip-hop": "嘻哈说唱",
    "lo-fi": "Lo-Fi低保真",
    "lofi": "Lo-Fi低保真",
    "r&b": "R&B节奏布鲁斯",
    "soul": "灵魂乐",
    "funk": "放克",
    "disco": "迪斯科",
    "rock": "摇滚",
    "indie rock": "独立摇滚",
    "alternative rock": "另类摇滚",
    "hard rock": "硬摇滚",
    "metal": "重金属",
    "blues": "布鲁斯",
    "jazz": "爵士",
    "classical": "古典交响",
    "orchestral": "管弦交响",
    "hybrid orchestral": "混合交响",
    "soundtrack": "影视原声",
    "score": "电影配乐",
    "acoustic": "原声吉他",
    "folk": "民谣",
    "world": "世界音乐",
    "latin": "拉丁节奏",
    "piano": "钢琴独奏",
    "strings": "弦乐",
    "percussion": "打击乐节奏",
    "drums": "鼓点节奏",
    "stomp": "踩踏打击乐",
    "beats": "节拍律动",
    "chillout": "弛放电子",
    "downtempo": "缓拍电子",
    "vlog": "Vlog",
    "background": "背景垫乐",
    "advertising": "商业广告",
    "commercial": "广告配乐",
    "fashion": "时尚走秀",
    "lifestyle": "生活方式",
    "documentary": "纪录片",
    "gaming": "游戏电竞",
}


def _split_hierarchy(raw: str) -> list[str]:
    if not raw:
        return []
    out: list[str] = []
    seen: set[str] = set()
    for part in re.split(r"[,;]+", raw):
        for sub in part.split(">"):
            s = sub.strip()
            if s and s.lower() not in seen:
                seen.add(s.lower())
                out.append(s)
    return out


def _localize(term: str, style: str) -> list[str]:
    cleaned = term.strip()
    if not cleaned:
        return []
    low = cleaned.lower()
    mapped = TERM_DICTIONARY.get(low)
    if style == "英文原词":
        return [cleaned]
    if style == "中文简洁":
        if mapped:
            return [mapped]
        if "/" in cleaned:
            parts = [p.strip() for p in cleaned.split("/")]
            tr = [TERM_DICTIONARY[p.lower()] for p in parts if p.lower() in TERM_DICTIONARY]
            if tr:
                return ["/".join(tr)]
        return [cleaned]
    # 中英双语
    if mapped and mapped.lower() != low:
        return [mapped, cleaned]
    return [mapped or cleaned]


def _extract_bpm(text: str) -> int | None:
    m = re.search(r"(\d{2,3})", text or "")
    if m:
        n = int(m.group(1))
        if 30 <= n <= 260:
            return n
    return None


def _tempo_bucket(bpm: int, style: str) -> str:
    if bpm < 85:
        return "Slow Tempo" if style == "英文原词" else "慢节奏"
    if bpm < 110:
        return "Mid Tempo" if style == "英文原词" else "中节奏"
    if bpm < 135:
        return "Fast Tempo" if style == "英文原词" else "快节奏"
    return "High Tempo" if style == "英文原词" else "极速高能"


def _classify_variant(stem: str, raw_audio_type: str, duration: float) -> tuple[str, str, str]:
    low_file = stem.lower()
    low_type = (raw_audio_type or "").lower()
    role = "未分类"
    sub = ""

    if "stem" in low_type or "_stem" in low_file or "stem_" in low_file or "stems" in low_file:
        role, sub = "分轨", "Stem"
    elif "loop" in low_type or "loop" in low_file:
        role = "循环段"
        m = re.search(r"loop\s*[-_]?(\d+)", stem, re.I)
        sub = f"Loop {m.group(1)}" if m else "Loop"
    elif "short" in low_type or "_short" in low_file or re.search(r"(^|[_-])(15s|30s|60s)([_-]|$)", low_file):
        role = "短版"
        m = re.search(r"short(\d+)", stem, re.I)
        sub = f"Short {m.group(1)}" if m else "Short"
    elif "full" in low_type or "_full" in low_file or duration >= 68:
        role, sub = "完整版", "Full"

    badge = sub
    if role == "短版" and duration > 0:
        sec = round(duration)
        bucket = "15s" if sec <= 20 else ("30s" if sec <= 40 else ("60s" if sec <= 68 else f"{sec}s"))
        badge = f"{bucket} · {sub}" if sub else bucket

    cleaned = re.sub(r"^\d+_(?:full|short\d*|loop\d*|stem\d*)_", "", stem, flags=re.I)
    cleaned = re.sub(r"_\d{4}$", "", cleaned)
    cleaned = cleaned.replace("-", " ").replace("_", " ").strip().title() or stem
    return role, badge, cleaned


def build_tags(
    provider: str,
    moods: list[str],
    genres: list[str],
    bpm: int | None,
    role: str,
    duration: float,
    ext: str,
    style: str = "中文简洁",
) -> list[str]:
    tags: list[str] = ["BGM"]
    if provider and provider != "本地音乐":
        tags.append(provider)
    for m in moods:
        tags.extend(_localize(m, style))
    for g in genres:
        tags.extend(_localize(g, style))
    if bpm and 30 <= bpm <= 260:
        tags.append(f"{bpm} BPM")
        tags.append(_tempo_bucket(bpm, style))
    if role and role != "未分类":
        role_en = {"完整版": "Full Track", "短版": "Shorts", "循环段": "Loop", "分轨": "Stems"}.get(role, role)
        tags.append(role_en if style == "英文原词" else role)
    if duration > 0 and (role == "短版" or duration <= 65):
        if duration < 20:
            tags.append("15s")
        elif duration < 40:
            tags.append("30s")
        elif duration < 68:
            tags.append("60s")
    if ext:
        tags.append(ext)
    out: list[str] = []
    seen: set[str] = set()
    for t in tags:
        if t and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    return out


def _read_mutagen_fields(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = {
        "title": "",
        "artist": "",
        "album": "",
        "website": "",
        "genre": "",
        "mood": "",
        "audio_type": "",
        "bpm": None,
        "isrc": "",
        "duration": 0.0,
        "sample_rate": None,
        "bitrate_kbps": None,
    }
    try:
        audio = MutagenFile(path)
    except Exception:
        return data
    if audio is None:
        return data

    if audio.info is not None:
        data["duration"] = round(float(getattr(audio.info, "length", 0.0) or 0.0), 2)
        sr = getattr(audio.info, "sample_rate", None)
        br = getattr(audio.info, "bitrate", None)
        data["sample_rate"] = int(sr) if sr else None
        data["bitrate_kbps"] = int(round(br / 1000)) if br else None

    tags = getattr(audio, "tags", None)
    if not tags:
        return data

    def first_text(val: Any) -> str:
        if val is None:
            return ""
        if hasattr(val, "text") and val.text:
            return ", ".join(str(x) for x in val.text).strip()
        if hasattr(val, "url") and val.url:
            return str(val.url).strip()
        if isinstance(val, (list, tuple)) and val:
            return ", ".join(str(x) for x in val).strip()
        return str(val).strip()

    for key, frame in tags.items():
        k = str(key)
        kl = k.lower()
        txt = first_text(frame)
        if not txt:
            continue
        if k == "TIT2" or kl in ("title", "\xa9nam"):
            if not data["title"]:
                data["title"] = txt
        elif k == "TPE1" or kl in ("artist", "\xa9art"):
            if not data["artist"]:
                data["artist"] = txt
        elif k == "TALB" or kl in ("album", "\xa9alb"):
            if not data["album"]:
                data["album"] = txt
        elif k.startswith(("WCOM", "WOAF", "WXXX")) or kl == "website":
            if not data["website"]:
                data["website"] = txt
        elif k == "TCON" or kl in ("genre", "\xa9gen"):
            if not data["genre"]:
                data["genre"] = txt
        elif k == "TBPM" or kl in ("bpm", "tmpo"):
            if data["bpm"] is None:
                data["bpm"] = _extract_bpm(txt)
        elif k == "TSRC" or kl == "isrc":
            if not data["isrc"]:
                data["isrc"] = txt
        elif k.startswith("TXXX:"):
            desc = k.split(":", 1)[1].strip().lower()
            if desc in ("mood", "moods"):
                data["mood"] = txt
            elif desc in ("audio type", "audiotype", "version"):
                data["audio_type"] = txt
            elif desc in ("bpm", "tempo") and data["bpm"] is None:
                data["bpm"] = _extract_bpm(txt)
            elif desc in ("genre", "genres") and not data["genre"]:
                data["genre"] = txt
        elif kl in ("mood", "moods"):
            data["mood"] = txt
        elif kl in ("audio type", "audiotype"):
            data["audio_type"] = txt

    if not data["website"] and data["album"].lower().startswith(("http://", "https://")):
        data["website"] = data["album"]
    return data


def _extract_zip_safe(zip_path: Path) -> Path | None:
    target = Path(tempfile.mkdtemp(prefix="cutvault-bgm-unzip-"))
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            for member in zf.infolist():
                if member.is_dir() or "__MACOSX" in member.filename:
                    continue
                dest = (target / member.filename).resolve()
                if not str(dest).startswith(str(target.resolve()) + os.sep):
                    continue  # ZipSlip protection
                dest.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(member) as src, dest.open("wb") as dst:
                    dst.write(src.read())
        return target
    except Exception:
        return None


def scan_bgm_inputs(inputs: list[str], style: str = "中文简洁", imported_paths: set[str] | None = None) -> list[dict[str, Any]]:
    imported_set = imported_paths or set()
    audio_files: list[Path] = []
    seen: set[str] = set()

    def add_if_audio(p: Path) -> None:
        if p.name.startswith(".") or p.name.startswith("._"):
            return
        if p.suffix.lower() not in SUPPORTED_BGM_EXTS or p.is_symlink() or not p.is_file():
            return
        rp = str(p.resolve())
        if rp not in seen:
            seen.add(rp)
            audio_files.append(p.resolve())

    def walk(folder: Path) -> None:
        for dp, dns, fns in os.walk(folder, followlinks=False):
            dns[:] = sorted([d for d in dns if not d.startswith(".") and d != "__MACOSX"])
            dp_path = Path(dp)
            for fn in sorted(fns):
                fp = dp_path / fn
                if fp.suffix.lower() == ".zip":
                    unpacked = _extract_zip_safe(fp)
                    if unpacked:
                        walk(unpacked)
                else:
                    add_if_audio(fp)

    for raw in inputs:
        p = Path(raw).expanduser()
        if not p.exists() or p.is_symlink():
            continue
        if p.is_dir():
            walk(p)
        elif p.suffix.lower() == ".zip":
            unpacked = _extract_zip_safe(p)
            if unpacked:
                walk(unpacked)
        else:
            add_if_audio(p)

    results: list[dict[str, Any]] = []
    for fp in audio_files:
        meta = _read_mutagen_fields(fp)
        bpm = meta["bpm"]
        if bpm is None:
            m = re.search(r"(\d{2,3})\s*bpm", fp.stem, re.I)
            if m:
                n = int(m.group(1))
                if 30 <= n <= 260:
                    bpm = n

        is_pb = (
            "premiumbeat" in (meta["website"] or "").lower()
            or "premiumbeat" in (meta["album"] or "").lower()
            or bool(re.match(r"^\d+_(full|short\d*|loop\d*|stem\d*)_", fp.stem, re.I))
        )
        provider = "PremiumBeat" if is_pb else "本地音乐"
        genres = _split_hierarchy(meta["genre"])
        moods = _split_hierarchy(meta["mood"])
        role, badge, cleaned_title = _classify_variant(fp.stem, meta["audio_type"], meta["duration"])
        title_core = meta["title"] or cleaned_title
        if role == "短版" and badge:
            display_name = f"{title_core} · {badge}"
        elif role == "循环段" and badge:
            display_name = f"{title_core} · {badge}"
        elif role == "分轨":
            display_name = f"{title_core} · Stem"
        elif role == "完整版":
            display_name = f"{title_core} · Full"
        else:
            display_name = title_core

        ext = fp.suffix.lstrip(".").upper()
        tags = build_tags(provider, moods, genres, bpm, role, meta["duration"], ext, style)
        fsize = fp.stat().st_size if fp.exists() else 0
        fid = str(fp)

        annotation_lines = [f"来源：{provider}（由剪辑武器库 BGM 整理台入库）"]
        if meta["artist"]:
            annotation_lines.append(f"作者：{meta['artist']}")
        if bpm:
            annotation_lines.append(f"BPM：{bpm}")
        if moods:
            annotation_lines.append(f"原始情绪：{', '.join(moods)}")
        if genres:
            annotation_lines.append(f"原始曲风：{', '.join(genres)}")
        if meta["audio_type"]:
            annotation_lines.append(f"音频类型：{meta['audio_type']}")
        if meta["isrc"]:
            annotation_lines.append(f"ISRC：{meta['isrc']}")
        annotation_lines.append(f"原始文件：{fp.name}")

        results.append({
            "id": fid,
            "filePath": fid,
            "fileName": fp.name,
            "fileExtension": ext,
            "fileSize": fsize,
            "duration": meta["duration"],
            "sampleRate": meta["sample_rate"],
            "bitRateKbps": meta["bitrate_kbps"],
            "rawTitle": title_core,
            "displayName": display_name,
            "artist": meta["artist"],
            "website": meta["website"],
            "rawGenres": genres,
            "rawMoods": moods,
            "rawAudioType": meta["audio_type"],
            "bpm": bpm,
            "isrc": meta["isrc"],
            "role": role,
            "variantBadge": badge,
            "sourceProvider": provider,
            "tags": tags,
            "selected": role != "分轨",
            "importedToEagle": fid in imported_set,
            "annotation": "\n".join(annotation_lines),
        })
    return results
