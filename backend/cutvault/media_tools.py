"""FFmpeg media preparation tools for downloaded videos.

Provides one-click post-processing directly inside CutVault using the already
bundled FFmpeg binary:
  1. Convert MKV/WebM/AV1/VP9/VFR videos into NLE-friendly CFR H.264/AAC MP4
     (imports cleanly into Final Cut Pro, Premiere Pro, and JianyingPro).
  2. Extract high-quality audio tracks (MP3 320kbps or WAV 48kHz 24-bit) for
     direct Eagle archiving or timeline editing.
"""

from __future__ import annotations

import os
import re
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any

DERIVED_SUFFIXES = (
    ("_剪辑友好H264.mp4", "mp4_h264", "剪辑友好 H.264 MP4"),
    ("_音频.mp3", "audio_mp3", "提取音频 MP3 (320k)"),
    ("_音频.wav", "audio_wav", "提取音频 WAV (48kHz)"),
)


def scan_derived_files(source_path: str) -> list[dict[str, Any]]:
    """Return existing derived files located alongside a downloaded video."""
    try:
        src = Path(source_path).expanduser().resolve()
    except OSError:
        return []
    if not src.parent.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for suffix, kind, label in DERIVED_SUFFIXES:
        candidate = src.parent / f"{src.stem}{suffix}"
        if candidate.is_file():
            try:
                size = candidate.stat().st_size
            except OSError:
                size = 0
            out.append({
                "kind": kind,
                "label": label,
                "path": str(candidate),
                "fileName": candidate.name,
                "sizeBytes": size,
            })
    return out


class MediaToolService:
    """Runs FFmpeg transcode & audio extraction tasks in background threads."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._tasks: dict[str, dict[str, Any]] = {}
        self._active_by_key: dict[tuple[str, str], str] = {}

    def list_tasks(self) -> list[dict[str, Any]]:
        with self._lock:
            items = list(self._tasks.values())
        items.sort(key=lambda x: x.get("createdAt", 0), reverse=True)
        return items[:60]

    def submit_transcode_mp4(self, source_path: str, job_id: str = "") -> dict[str, Any]:
        return self._submit(source_path, "mp4_h264", job_id)

    def submit_extract_audio(self, source_path: str, fmt: str = "mp3", job_id: str = "") -> dict[str, Any]:
        clean_fmt = (fmt or "mp3").strip().lower()
        if clean_fmt not in ("mp3", "wav"):
            raise ValueError("音频提取仅支持 mp3 或 wav 格式")
        return self._submit(source_path, f"audio_{clean_fmt}", job_id)

    def _submit(self, source_path: str, mode: str, job_id: str) -> dict[str, Any]:
        src = Path(source_path).expanduser().resolve()
        if not src.is_file():
            raise ValueError("源视频文件不存在，可能已被移动或删除")

        suffix_map = {
            "mp4_h264": ("_剪辑友好H264.mp4", "转剪辑友好 MP4 (H.264)"),
            "audio_mp3": ("_音频.mp3", "提取音频 MP3 (320kbps)"),
            "audio_wav": ("_音频.wav", "提取音频 WAV (48kHz)"),
        }
        suffix, label = suffix_map[mode]
        out_path = src.parent / f"{src.stem}{suffix}"

        # If output already exists and non-empty, return completed immediately (reused)
        if out_path.is_file() and out_path.stat().st_size > 1024:
            task = {
                "id": uuid.uuid4().hex[:12],
                "jobId": job_id,
                "mode": mode,
                "label": label,
                "sourcePath": str(src),
                "outputPath": str(out_path),
                "status": "completed",
                "reused": True,
                "progress": 100,
                "error": "",
                "createdAt": time.time(),
            }
            with self._lock:
                self._tasks[task["id"]] = task
            return dict(task)

        dedupe_key = (str(src), mode)
        with self._lock:
            existing_id = self._active_by_key.get(dedupe_key)
            if existing_id and existing_id in self._tasks:
                t = self._tasks[existing_id]
                if t["status"] in ("queued", "running"):
                    return dict(t)

            task_id = uuid.uuid4().hex[:12]
            task = {
                "id": task_id,
                "jobId": job_id,
                "mode": mode,
                "label": label,
                "sourcePath": str(src),
                "outputPath": str(out_path),
                "status": "running",
                "reused": False,
                "progress": 0,
                "error": "",
                "createdAt": time.time(),
            }
            self._tasks[task_id] = task
            self._active_by_key[dedupe_key] = task_id

        threading.Thread(
            target=self._run_ffmpeg,
            args=(task_id, src, out_path, mode, dedupe_key),
            daemon=True,
        ).start()
        return dict(task)

    def _run_ffmpeg(self, task_id: str, src: Path, out_path: Path, mode: str, dedupe_key: tuple[str, str]) -> None:
        from medialink.worker import ffmpeg_path

        partial = out_path.with_name(f".{out_path.stem}.{task_id}.tmp{out_path.suffix}")
        try:
            ffmpeg = ffmpeg_path()
            # Probe total duration for percentage progress
            duration_s = self._probe_duration(ffmpeg, src)

            if mode == "mp4_h264":
                cmd = [
                    ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-progress", "pipe:1", "-nostats",
                    "-i", str(src),
                    "-map", "0:v:0", "-map", "0:a:0?",
                    "-c:v", "libx264", "-preset", "fast", "-crf", "18",
                    "-pix_fmt", "yuv420p", "-fps_mode", "cfr",
                    "-c:a", "aac", "-b:a", "256k", "-ar", "48000",
                    "-movflags", "+faststart",
                    str(partial),
                ]
            elif mode == "audio_mp3":
                cmd = [
                    ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-progress", "pipe:1", "-nostats",
                    "-i", str(src),
                    "-vn", "-map", "0:a:0",
                    "-c:a", "libmp3lame", "-b:a", "320k", "-ar", "48000",
                    "-id3v2_version", "3",
                    str(partial),
                ]
            else:  # audio_wav
                cmd = [
                    ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-progress", "pipe:1", "-nostats",
                    "-i", str(src),
                    "-vn", "-map", "0:a:0",
                    "-c:a", "pcm_s24le", "-ar", "48000",
                    str(partial),
                ]

            popen_kwargs: dict[str, Any] = dict(
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            if os.name == "nt":
                popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

            proc = subprocess.Popen(cmd, **popen_kwargs)
            if proc.stdout:
                for line in proc.stdout:
                    if line.startswith("out_time_us=") and duration_s > 0:
                        try:
                            us = int(line.split("=", 1)[1].strip())
                            pct = max(1, min(99, int((us / 1_000_000.0) / duration_s * 100)))
                            with self._lock:
                                if task_id in self._tasks:
                                    self._tasks[task_id]["progress"] = pct
                        except ValueError:
                            pass
            stderr_text = proc.stderr.read() if proc.stderr else ""
            rc = proc.wait()

            if rc != 0 or not partial.is_file() or partial.stat().st_size == 0:
                if partial.exists():
                    try:
                        partial.unlink()
                    except OSError:
                        pass
                err_msg = stderr_text.strip()[-400:] or f"FFmpeg 退出码 {rc}"
                if "matches no streams" in err_msg.lower() and mode.startswith("audio_"):
                    err_msg = "该视频文件不包含音轨，无法提取音频。"
                with self._lock:
                    if task_id in self._tasks:
                        self._tasks[task_id]["status"] = "failed"
                        self._tasks[task_id]["error"] = err_msg
                return

            os.replace(partial, out_path)
            with self._lock:
                if task_id in self._tasks:
                    self._tasks[task_id]["status"] = "completed"
                    self._tasks[task_id]["progress"] = 100
                    self._tasks[task_id]["outputPath"] = str(out_path)
        except Exception as exc:
            if partial.exists():
                try:
                    partial.unlink()
                except OSError:
                    pass
            with self._lock:
                if task_id in self._tasks:
                    self._tasks[task_id]["status"] = "failed"
                    self._tasks[task_id]["error"] = str(exc)
        finally:
            with self._lock:
                if self._active_by_key.get(dedupe_key) == task_id:
                    self._active_by_key.pop(dedupe_key, None)

    @staticmethod
    def _probe_duration(ffmpeg: str, src: Path) -> float:
        try:
            kwargs: dict[str, Any] = dict(stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
            if os.name == "nt":
                kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            p = subprocess.run([ffmpeg, "-hide_banner", "-i", str(src)], timeout=5, **kwargs)
            m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", p.stderr or "")
            if m:
                return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
        except Exception:
            pass
        return 0.0
