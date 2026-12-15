"""Backward-compatible preferences store (JSON, atomic writes)."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

DEFAULTS: dict[str, Any] = {
    "libraryRoots": [],
    "soundRoots": [],
    "favorites": [],
    "overrides": {},
    "recentSounds": [],
    "previewVolume": 0.55,
    "autoPreview": False,
    "loopPreview": False,
    "eagleAutoImportNCM": True,
    "eagleAutoImportVideo": False,
    "eagleBGMFolderId": "",
    "eagleBGMFolderName": "默认根目录",
    "eagleVideoFolderId": "",
    "eagleVideoFolderName": "默认根目录",
    "eagleBGMTags": "BGM, NCM",
    "eagleVideoTags": "视频素材, 参考",
    "eagleAPIToken": "",
    "eagleImportedJobIDs": [],
    "eagleImportedAudioPaths": [],
    "bgmTagStyle": "中文简洁",
    "onboardingWelcomeSeen": False,
    "onboardingSeenTabs": [],
}


class PreferencesStore:
    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.path = self.data_dir / "preferences.json"
        self.lock = threading.RLock()
        self._data: dict[str, Any] = dict(DEFAULTS)
        self.readable = True
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                merged = dict(DEFAULTS)
                merged.update(raw)
                # Ensure list types stay lists
                for list_key in ("libraryRoots", "soundRoots", "favorites", "recentSounds", "eagleImportedJobIDs", "eagleImportedAudioPaths", "onboardingSeenTabs"):
                    val = merged.get(list_key)
                    merged[list_key] = list(val) if isinstance(val, list) else []
                if not isinstance(merged.get("overrides"), dict):
                    merged["overrides"] = {}
                self._data = merged
        except (OSError, ValueError):
            self.readable = False

    def get_all(self) -> dict[str, Any]:
        with self.lock:
            return json.loads(json.dumps(self._data))

    def get(self, key: str, default: Any = None) -> Any:
        with self.lock:
            return self._data.get(key, default)

    def update(self, patch: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            if not self.readable:
                raise RuntimeError("偏好设置文件无法读取，已暂停写入以保护原有收藏和标注。")
            for k, v in patch.items():
                if k in DEFAULTS:
                    self._data[k] = v
            self._save_unlocked()
            return json.loads(json.dumps(self._data))

    def mark_eagle_job_imported(self, job_id: str) -> None:
        with self.lock:
            ids = list(self._data.get("eagleImportedJobIDs") or [])
            if job_id not in ids:
                ids.insert(0, job_id)
                self._data["eagleImportedJobIDs"] = ids[:500]
                self._save_unlocked()

    def mark_eagle_audio_imported(self, file_path: str) -> None:
        norm = str(Path(file_path).resolve())
        with self.lock:
            paths = list(self._data.get("eagleImportedAudioPaths") or [])
            if norm not in paths:
                paths.insert(0, norm)
                self._data["eagleImportedAudioPaths"] = paths[:5000]
                self._save_unlocked()

    def _save_unlocked(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self._data, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(tmp, self.path)
