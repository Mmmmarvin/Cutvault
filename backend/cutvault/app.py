"""Unified Cross-Platform FastAPI application for CutVault v2.0 (macOS + Windows).

Combines all MediaLink 2.2 routes (video downloading, Douyin/Xiaohongshu/Commerce verification,
NCM -> MP3 conversion) with CutVault's cross-platform NLE cache cleaner, folder-tree sound
library, PremiumBeat BGM organizer, and Eagle 4.0 direct integration.
"""

from __future__ import annotations

import hmac
import mimetypes
import os
import sys
from pathlib import Path
from typing import Any

from fastapi import HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from medialink.server import create_app as create_medialink_app

from . import __version__
from .bgm_organizer import build_tags, scan_bgm_inputs
from .cache_cleaner import CacheCleanerService
from .eagle_client import EagleClient, parse_tags
from .paths import cutdesk_data_dir, default_download_dir, medialink_data_dir, platform_name
from .prefs import PreferencesStore
from .sound_library import AUDIO_EXTENSIONS, SoundLibraryService
from .win_clipboard import copy_files_to_windows_clipboard


class PrefsPatch(BaseModel):
    patch: dict[str, Any]


class CacheScanInput(BaseModel):
    extra_roots: list[str] | None = None
    include_defaults: bool = True


class CacheCleanInput(BaseModel):
    editor: str
    paths: list[str] = Field(min_length=1, max_length=200)
    permanently: bool = False


class SoundIndexInput(BaseModel):
    roots: list[str] | None = None


class SoundFavoriteInput(BaseModel):
    sound_id: str


class SoundOverrideInput(BaseModel):
    sound_id: str
    title: str = ""
    tags: str = ""
    reset: bool = False


class SoundRecentInput(BaseModel):
    sound_id: str


class BGMScanInput(BaseModel):
    paths: list[str] = Field(min_length=1, max_length=200)
    style: str = "中文简洁"


class BGMRetagInput(BaseModel):
    items: list[dict[str, Any]]
    style: str = "中文简洁"


class EagleFolderCreateInput(BaseModel):
    folder_name: str = Field(min_length=1, max_length=200)
    parent_id: str = ""


class EagleImportInput(BaseModel):
    file_path: str
    name: str = ""
    website: str = ""
    tags: list[str] | str = Field(default_factory=list)
    folder_id: str = ""
    annotation: str = ""
    job_id: str = ""
    kind: str = "bgm"  # bgm | video | sound


class CopyFilesInput(BaseModel):
    paths: list[str] = Field(min_length=1, max_length=200)


def create_cutvault_app(
    token: str,
    medialink_dir: str | Path | None = None,
    cutdesk_dir: str | Path | None = None,
    renderer_dir: str | Path | None = None,
    worker_command: list[str] | None = None,
):
    ml_dir = medialink_data_dir(medialink_dir)
    cd_dir = cutdesk_data_dir(cutdesk_dir)
    ml_dir.mkdir(parents=True, exist_ok=True)
    cd_dir.mkdir(parents=True, exist_ok=True)

    # Determine worker command so subprocess calls back into unified cutvault entry
    if worker_command is None:
        if getattr(sys, "frozen", False):
            worker_command = [sys.executable]
        else:
            worker_command = [sys.executable, "-m", "cutvault"]

    app = create_medialink_app(ml_dir, token, command=worker_command)
    # Set sensible cross-platform default download dir if never configured
    if not app.state.store.setting("directory"):
        app.state.store.setting("directory", str(default_download_dir()))

    prefs = PreferencesStore(cd_dir)
    cleaner = CacheCleanerService(cd_dir)
    sounds = SoundLibraryService()
    eagle = EagleClient()
    allowed_bgm_audio: set[str] = set()

    app.state.cutvault_prefs = prefs
    app.state.cutvault_cleaner = cleaner
    app.state.cutvault_sounds = sounds
    app.state.cutvault_eagle = eagle

    # Remove default medialink index/static routes so we can serve CutVault's unified dark-red UI
    app.router.routes = [
        r for r in app.router.routes
        if getattr(r, "path", None) not in ("/", "/static")
    ]

    # ---------- Bootstrap & Preferences ----------

    @app.get("/api/cutvault/bootstrap")
    def cutvault_bootstrap():
        p = prefs.get_all()
        eagle_status = eagle.status(p.get("eagleAPIToken", ""))
        return {
            "version": __version__,
            "platform": platform_name(),
            "prefs": p,
            "eagle": eagle_status,
            "appleSoundRoot": sounds.apple_root_available(),
            "soundIndex": sounds.snapshot(),
            "cleanupHistoryCount": len(cleaner.get_history()),
        }

    @app.put("/api/cutvault/prefs")
    def cutvault_update_prefs(body: PrefsPatch):
        try:
            updated = prefs.update(body.patch)
            return {"prefs": updated}
        except RuntimeError as exc:
            raise HTTPException(400, str(exc))

    # ---------- Cross-Platform NLE Cache Cleaner ----------

    @app.post("/api/cache/scan")
    def cache_scan(body: CacheScanInput):
        roots = body.extra_roots if body.extra_roots is not None else prefs.get("libraryRoots", [])
        return cleaner.scan(extra_roots=roots, include_defaults=body.include_defaults)

    @app.post("/api/cache/clean")
    def cache_clean(body: CacheCleanInput):
        try:
            return cleaner.clean_paths(body.editor, body.paths, permanently=body.permanently)
        except RuntimeError as exc:
            raise HTTPException(409, str(exc))

    @app.get("/api/cache/history")
    def cache_history():
        return {"records": cleaner.get_history()}

    # ---------- Sound FX Library (Preserved Multi-Level Folder Tree) ----------

    @app.post("/api/sounds/index")
    def sounds_index(body: SoundIndexInput):
        roots = body.roots if body.roots is not None else prefs.get("soundRoots", [])
        overrides = prefs.get("overrides", {})
        return sounds.index_roots(roots, overrides=overrides)

    @app.get("/api/sounds/query")
    def sounds_query(
        q: str = "",
        category: str = "全部分类",
        source: str = "全部来源",
        folder: str = "",
        include_subfolders: bool = True,
        filter_mode: str = "全部音效",
        sort_by: str = "名称",
    ):
        favs = set(prefs.get("favorites", []))
        recents = list(prefs.get("recentSounds", []))
        data = sounds.query(
            q=q,
            category=category,
            source=source,
            folder=folder,
            include_subfolders=include_subfolders,
            filter_mode=filter_mode,
            sort_by=sort_by,
            favorites=favs,
            recents=recents,
        )
        data["snapshot"] = sounds.snapshot()
        return data

    @app.get("/api/sounds/waveform")
    def sounds_waveform(path: str = Query(...)):
        norm = str(Path(path).expanduser().resolve())
        if not _is_allowed_audio(norm, sounds, allowed_bgm_audio, app.state.store):
            raise HTTPException(403, "仅允许读取已索引或已生成的本地音频波形")
        return {"peaks": sounds.extract_waveform(norm, 80)}

    @app.post("/api/sounds/favorite")
    def sounds_toggle_favorite(body: SoundFavoriteInput):
        favs = list(prefs.get("favorites", []))
        if body.sound_id in favs:
            favs.remove(body.sound_id)
            active = False
        else:
            favs.append(body.sound_id)
            active = True
        prefs.update({"favorites": favs})
        return {"favorite": active, "favorites": favs}

    @app.post("/api/sounds/override")
    def sounds_override(body: SoundOverrideInput):
        overrides = dict(prefs.get("overrides", {}))
        if body.reset:
            overrides.pop(body.sound_id, None)
        else:
            overrides[body.sound_id] = {"title": body.title.strip(), "tags": body.tags.strip()}
        prefs.update({"overrides": overrides})
        sounds.index_roots(prefs.get("soundRoots", []), overrides=overrides)
        return {"overrides": overrides, "snapshot": sounds.snapshot()}

    @app.post("/api/sounds/recent")
    def sounds_record_recent(body: SoundRecentInput):
        recents = [x for x in prefs.get("recentSounds", []) if x != body.sound_id]
        recents.insert(0, body.sound_id)
        prefs.update({"recentSounds": recents[:100]})
        return {"recentSounds": recents[:100]}

    # ---------- BGM Organizer (PremiumBeat ID3 / Mood / Genre / BPM) ----------

    @app.post("/api/bgm/scan")
    def bgm_scan(body: BGMScanInput):
        imported = set(prefs.get("eagleImportedAudioPaths", []))
        tracks = scan_bgm_inputs(body.paths, style=body.style, imported_paths=imported)
        for tr in tracks:
            allowed_bgm_audio.add(tr["filePath"])
        return {"tracks": tracks}

    @app.post("/api/bgm/retag")
    def bgm_retag(body: BGMRetagInput):
        out = []
        for item in body.items:
            tags = build_tags(
                provider=item.get("sourceProvider", "本地音乐"),
                moods=item.get("rawMoods") or [],
                genres=item.get("rawGenres") or [],
                bpm=item.get("bpm"),
                role=item.get("role", "未分类"),
                duration=float(item.get("duration") or 0.0),
                ext=item.get("fileExtension", ""),
                style=body.style,
            )
            out.append({"id": item.get("id"), "tags": tags})
        return {"items": out}

    # ---------- Eagle 4.0 Direct Integration ----------

    @app.get("/api/eagle/status")
    def eagle_status():
        return eagle.status(prefs.get("eagleAPIToken", ""))

    @app.post("/api/eagle/launch")
    def eagle_launch():
        ok = eagle.launch()
        if not ok:
            raise HTTPException(404, "未在系统默认安装位置找到 Eagle，请手动打开 Eagle。")
        return {"launched": True}

    @app.post("/api/eagle/folder")
    def eagle_create_folder(body: EagleFolderCreateInput):
        try:
            created = eagle.create_folder(body.folder_name, body.parent_id, token=prefs.get("eagleAPIToken", ""))
            return {"folder": created, "status": eagle.status(prefs.get("eagleAPIToken", ""))}
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(400, str(exc))

    @app.post("/api/eagle/import")
    def eagle_import(body: EagleImportInput):
        tag_list = parse_tags(body.tags)
        try:
            eagle.add_from_path(
                file_path=body.file_path,
                name=body.name,
                website=body.website,
                tags=tag_list,
                folder_id=body.folder_id,
                annotation=body.annotation,
                token=prefs.get("eagleAPIToken", ""),
            )
        except ConnectionError as exc:
            raise HTTPException(503, str(exc))
        except FileNotFoundError as exc:
            raise HTTPException(404, str(exc))
        except RuntimeError as exc:
            raise HTTPException(400, str(exc))

        if body.job_id:
            prefs.mark_eagle_job_imported(body.job_id)
        if body.kind == "bgm":
            prefs.mark_eagle_audio_imported(body.file_path)
        return {
            "imported": True,
            "importedJobIDs": prefs.get("eagleImportedJobIDs", []),
            "importedAudioPaths": prefs.get("eagleImportedAudioPaths", []),
        }

    # ---------- Native Windows CF_HDROP Clipboard ----------

    @app.post("/api/cutvault/copy-files")
    def copy_files_win(body: CopyFilesInput):
        ok, detail = copy_files_to_windows_clipboard(body.paths)
        if not ok:
            raise HTTPException(400, detail or "写入剪贴板失败")
        return {"ok": True, "count": len(body.paths)}

    # ---------- Safe Local Audio Streaming (for HTML5 <audio> playback) ----------

    @app.get("/media/audio")
    def stream_audio(request: Request, path: str = Query(...), t: str = Query(...)):
        if not hmac.compare_digest(t, token):
            raise HTTPException(401, "未授权访问本地音频流")
        norm = str(Path(path).expanduser().resolve())
        if not _is_allowed_audio(norm, sounds, allowed_bgm_audio, app.state.store):
            raise HTTPException(403, "仅允许播放已索引的音效、BGM 或本工具生成的音频文件")
        target = Path(norm)
        if not target.is_file():
            raise HTTPException(404, "音频文件不存在")
        mime, _ = mimetypes.guess_type(str(target))
        return FileResponse(target, media_type=mime or "audio/mpeg")

    # ---------- Unified Frontend Renderer Static Hosting ----------

    resolved_renderer = _locate_renderer_dir(renderer_dir)
    if resolved_renderer and (resolved_renderer / "index.html").is_file():
        @app.get("/")
        def index():
            return FileResponse(resolved_renderer / "index.html")

        app.mount("/static", StaticFiles(directory=resolved_renderer), name="cutvault-static")
    else:
        @app.get("/")
        def index_fallback():
            return JSONResponse({"status": "CutVault Engine Online", "version": __version__})

    return app


def _locate_renderer_dir(override: str | Path | None) -> Path | None:
    if override:
        p = Path(override).expanduser().resolve()
        if p.is_dir():
            return p
    if getattr(sys, "frozen", False):
        candidate = Path(sys._MEIPASS) / "renderer"
        if candidate.is_dir():
            return candidate
    repo_candidate = Path(__file__).resolve().parents[2] / "desktop" / "renderer"
    if repo_candidate.is_dir():
        return repo_candidate
    return None


def _is_allowed_audio(norm_path: str, sounds: SoundLibraryService, bgm_set: set[str], store: Any) -> bool:
    p = Path(norm_path)
    if p.suffix.lower() not in AUDIO_EXTENSIONS:
        return False
    if norm_path in bgm_set or sounds.is_known_audio(norm_path):
        return True
    try:
        for job in store.all():
            for fp in job.get("files") or []:
                if str(Path(fp).resolve()) == norm_path:
                    return True
    except Exception:
        pass
    return False
