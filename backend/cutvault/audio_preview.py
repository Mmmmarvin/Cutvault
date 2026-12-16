"""Universal audio preview resolver for Chromium/Electron HTML5 <audio>.

Chromium natively plays MP3, M4A/AAC, OGG, FLAC, and standard 8/16-bit PCM WAV,
but CANNOT decode Apple .caf (used by Final Cut Pro Sound Effects), .aif/.aiff,
or high-bit-depth / ADPCM WAV files.

This module transparently decodes unsupported audio formats on demand into a
fast disk-cached 44.1kHz 16-bit stereo WAV using the bundled FFmpeg binary so
previewing and seeking work reliably across macOS and Windows.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import threading
import wave
from pathlib import Path
from typing import Any

BROWSER_NATIVE_EXTS = {".mp3", ".m4a", ".ogg", ".flac", ".aac"}
MAX_CACHE_BYTES = 300 * 1024 * 1024  # 300 MB soft cap


def _is_browser_safe_wav(path: Path) -> bool:
    try:
        with wave.open(str(path), "rb") as w:
            return w.getcomptype() == "NONE" and w.getsampwidth() in (1, 2) and w.getnchannels() in (1, 2)
    except Exception:
        return False


class AudioPreviewCache:
    """Thread-safe on-demand FFmpeg WAV preview transcoder with disk caching."""

    def __init__(self, cache_dir: Path) -> None:
        self.cache_dir = Path(cache_dir)
        self._guard = threading.RLock()
        self._key_locks: dict[str, threading.Lock] = {}

    def resolve_playable(self, source: Path) -> tuple[Path, str]:
        """Return (playable_file_path, media_type) safe for HTML5 <audio>."""
        ext = source.suffix.lower()
        if ext in BROWSER_NATIVE_EXTS:
            mime_map = {
                ".mp3": "audio/mpeg",
                ".m4a": "audio/mp4",
                ".aac": "audio/aac",
                ".ogg": "audio/ogg",
                ".flac": "audio/flac",
            }
            return source, mime_map.get(ext, "audio/mpeg")
        if ext == ".wav" and _is_browser_safe_wav(source):
            return source, "audio/wav"

        # Transcode .caf / .aif / .aiff / non-standard .wav to standard 16-bit PCM WAV
        st = source.stat()
        key = hashlib.sha1(f"{source}|{st.st_size}|{st.st_mtime_ns}".encode("utf-8", errors="replace")).hexdigest()[:24]
        cached = self.cache_dir / f"{key}.wav"
        if cached.is_file() and cached.stat().st_size > 44:
            return cached, "audio/wav"

        with self._guard:
            lock = self._key_locks.setdefault(key, threading.Lock())

        with lock:
            if cached.is_file() and cached.stat().st_size > 44:
                return cached, "audio/wav"
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            tmp = self.cache_dir / f".{key}.{os.getpid()}.tmp.wav"
            try:
                from medialink.worker import ffmpeg_path
                ffmpeg = ffmpeg_path()
                kwargs: dict[str, Any] = dict(
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
                if os.name == "nt":
                    kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                proc = subprocess.run(
                    [
                        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                        "-i", str(source),
                        "-vn", "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le",
                        "-f", "wav", str(tmp),
                    ],
                    timeout=15,
                    **kwargs,
                )
                if proc.returncode != 0 or not tmp.is_file() or tmp.stat().st_size <= 44:
                    err = (proc.stderr or "").strip()[-300:]
                    raise RuntimeError(err or f"音频解码失败（退出码 {proc.returncode}）")
                os.replace(tmp, cached)
            finally:
                if tmp.exists():
                    try:
                        tmp.unlink()
                    except OSError:
                        pass
            self._prune_if_needed()
            return cached, "audio/wav"

    def _prune_if_needed(self) -> None:
        try:
            files = [p for p in self.cache_dir.iterdir() if p.is_file() and p.suffix == ".wav"]
            total = sum(p.stat().st_size for p in files)
            if total <= MAX_CACHE_BYTES:
                return
            files.sort(key=lambda p: p.stat().st_mtime)
            for p in files:
                if total <= MAX_CACHE_BYTES * 0.7:
                    break
                sz = p.stat().st_size
                try:
                    p.unlink()
                    total -= sz
                except OSError:
                    pass
        except OSError:
            pass
