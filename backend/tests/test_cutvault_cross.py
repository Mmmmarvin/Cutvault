"""Cross-platform automated test suite for CutVault v2.0 backend."""

from __future__ import annotations

import io
import os
import struct
import wave
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cutvault.app import create_cutvault_app
from cutvault.bgm_organizer import build_tags, scan_bgm_inputs
from cutvault.cache_cleaner import CacheCleanerService, is_whitelisted_cache_path
from cutvault.sound_library import SoundLibraryService


def _write_wav(path: Path, seconds: float = 0.2, rate: int = 16000) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    nframes = int(seconds * rate)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(struct.pack("<h", 8000) * nframes)


def test_cache_scanner_and_whitelist_safety(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("cutvault.cache_cleaner.detect_running_editors", lambda: {"fcp": False, "premiere": False, "jianying": False})
    # 1. Synthetic Final Cut Pro library
    fcp = tmp_path / "Demo.fcpbundle"
    ev = fcp / "Event1"
    (ev / "CurrentVersion.fcpevent").parent.mkdir(parents=True, exist_ok=True)
    (ev / "CurrentVersion.fcpevent").write_text("db")
    orig = ev / "Original Media" / "clip.mov"
    orig.parent.mkdir(parents=True, exist_ok=True)
    orig.write_bytes(b"original-video-data" * 10)
    render = ev / "Render Files" / "High Quality Media" / "frame.dat"
    render.parent.mkdir(parents=True, exist_ok=True)
    render.write_bytes(b"render-cache" * 100)

    # 2. Synthetic Premiere Pro previews + protected Auto-Save
    pr_proj = tmp_path / "Lexar_TVC_PR"
    pr_preview = pr_proj / "Adobe Premiere Pro Video Previews" / "preview.mpeg"
    pr_preview.parent.mkdir(parents=True, exist_ok=True)
    pr_preview.write_bytes(b"preview-data" * 50)
    pr_autosave = pr_proj / "Adobe Premiere Pro Auto-Save" / "proj.prproj"
    pr_autosave.parent.mkdir(parents=True, exist_ok=True)
    pr_autosave.write_text("autosave-safe")

    # 3. Synthetic JianyingPro custom cache + protected draft_content.json
    jy = tmp_path / "JianyingPro_Workspace"
    jy_cache = jy / "Cache" / "effect_tmp.bin"
    jy_cache.parent.mkdir(parents=True, exist_ok=True)
    jy_cache.write_bytes(b"jy-cache" * 40)
    (jy / "draft_content.json").write_text("{}")

    cleaner = CacheCleanerService(tmp_path / "state")
    res = cleaner.scan(extra_roots=[str(tmp_path)], include_defaults=False)
    editors = {p["editor"] for p in res["projects"]}
    assert {"fcp", "premiere", "jianying"}.issubset(editors)

    # Whitelist checks
    assert is_whitelisted_cache_path(render.parent) is True
    assert is_whitelisted_cache_path(pr_preview.parent) is True
    assert is_whitelisted_cache_path(jy_cache.parent) is True
    assert is_whitelisted_cache_path(orig.parent) is False
    assert is_whitelisted_cache_path(pr_autosave.parent) is False
    assert is_whitelisted_cache_path(jy) is False

    # Permanent clean only deletes whitelisted cache & rejects non-whitelisted
    out = cleaner.clean_paths("fcp", [str(render.parent), str(orig.parent)], permanently=True)
    assert out["removedCount"] == 1
    assert not render.parent.exists()
    assert orig.exists()
    assert len(out["skipped"]) == 1


def test_sound_library_folder_tree_and_pinyin_search(tmp_path: Path):
    sfx_root = tmp_path / "Sound FX_音效合集"
    _write_wav(sfx_root / "01. BUBBLES" / "Bubble Pop 01.wav")
    _write_wav(sfx_root / "04. CLICKS" / "Click 1 (digital).wav")
    _write_wav(sfx_root / "04. CLICKS" / "Click 2 (mechanic).wav")
    _write_wav(sfx_root / "SFX For Transitions" / "Whooshes" / "Fast Whoosh 01.wav")

    svc = SoundLibraryService()
    snap = svc.index_roots([str(sfx_root)])
    assert snap["total"] == 4
    assert len(snap["folderTree"]) == 1
    root_node = snap["folderTree"][0]
    child_raw_names = [c["rawName"] for c in root_node["children"]]
    assert child_raw_names == ["01. BUBBLES", "04. CLICKS", "SFX For Transitions"]
    assert "气泡" in root_node["children"][0]["name"]
    assert "点击" in root_node["children"][1]["name"]

    # Nested folder check
    trans_node = root_node["children"][2]
    assert trans_node["children"][0]["rawName"] == "Whooshes"
    assert trans_node["children"][0]["count"] == 1

    # Smart category, folder filter & automatic Chinese translation
    clicks_dir = str((sfx_root / "04. CLICKS").resolve())
    q_folder = svc.query(folder=clicks_dir)
    assert q_folder["matched"] == 2
    assert all(i["category"] == "点击按键" for i in q_folder["items"])
    assert "点击" in q_folder["items"][0]["title"]
    assert "电子" in q_folder["items"][0]["title"]

    # Pinyin search ("zhuan chang" -> 动效转场)
    q_py = svc.query(q="zhuanchang")
    assert q_py["matched"] == 1
    assert "Whoosh" in q_py["items"][0]["originalName"]

    # Waveform extraction on WAV
    peaks = svc.extract_waveform(str((sfx_root / "04. CLICKS" / "Click 1 (digital).wav").resolve()), 40)
    assert len(peaks) == 40
    assert max(peaks) > 0.1


def test_bgm_organizer_tags_and_zip_unpack(tmp_path: Path):
    tags_cn = build_tags(
        provider="PremiumBeat",
        moods=["Sci-Fi / Future", "Aggressive", "Action / Sports"],
        genres=["Pop", "Electro Pop"],
        bpm=120,
        role="短版",
        duration=30.5,
        ext="MP3",
        style="中文简洁",
    )
    assert "PremiumBeat" in tags_cn
    assert "科幻未来" in tags_cn
    assert "电子流行" in tags_cn
    assert "120 BPM" in tags_cn
    assert "快节奏" in tags_cn
    assert "30s" in tags_cn

    # Test ZIP auto-unpacking with PremiumBeat filename
    zpath = tmp_path / "pb_pack.zip"
    wav_buf = io.BytesIO()
    with wave.open(wav_buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x00\x00" * 1600)
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.writestr("344_short2_cyber-drive_0030.wav", wav_buf.getvalue())

    scanned = scan_bgm_inputs([str(zpath)], style="中文简洁")
    assert len(scanned) == 1
    assert scanned[0]["sourceProvider"] == "PremiumBeat"
    assert scanned[0]["role"] == "短版"


def test_real_premiumbeat_sample_if_present():
    sample = Path("/Users/marvin/Downloads/344_short_absolutely-bombastic_mp3")
    if not sample.is_dir():
        pytest.skip("Local PremiumBeat sample directory not present in CI")
    tracks = scan_bgm_inputs([str(sample)], style="中文简洁")
    assert len(tracks) == 3
    for tr in tracks:
        assert tr["sourceProvider"] == "PremiumBeat"
        assert tr["bpm"] == 120
        assert tr["artist"] == "Luciano Music Co."
        assert "科幻未来" in tr["tags"]
        assert "动作运动" in tr["tags"]
        assert "电子流行" in tr["tags"]


def test_unified_fastapi_endpoints_and_auth(tmp_path: Path):
    token = "test-secret-token"
    app = create_cutvault_app(
        token=token,
        medialink_dir=tmp_path / "ml",
        cutdesk_dir=tmp_path / "cd",
    )
    with TestClient(app) as client:
        # Unauthenticated request rejected
        assert client.get("/api/cutvault/bootstrap").status_code == 401

        headers = {"Authorization": f"Bearer {token}"}
        boot = client.get("/api/cutvault/bootstrap", headers=headers)
        assert boot.status_code == 200
        data = boot.json()
        assert data["version"] == "2.1.2"
        assert data["prefs"]["onboardingWelcomeSeen"] is False
        assert data["prefs"]["onboardingSeenTabs"] == []

        # Persist onboarding state
        upd = client.put(
            "/api/cutvault/prefs",
            headers=headers,
            json={"patch": {"onboardingWelcomeSeen": True, "onboardingSeenTabs": ["cache", "sounds"]}},
        )
        assert upd.status_code == 200
        assert upd.json()["prefs"]["onboardingWelcomeSeen"] is True
        assert upd.json()["prefs"]["onboardingSeenTabs"] == ["cache", "sounds"]

        st = client.get("/api/state", headers=headers)
        assert st.status_code == 200
        assert "jobs" in st.json()

        scan = client.post("/api/cache/scan", headers=headers, json={"extra_roots": [str(tmp_path)], "include_defaults": False})
        assert scan.status_code == 200
        assert scan.json()["totalCacheBytes"] == 0


def test_worker_emit_safe_under_gbk_stdout(monkeypatch):
    """Regression test for Windows cp936/GBK stdout crashing on Korean/Japanese/Emoji video titles."""
    import json
    import sys
    from medialink import worker

    raw = io.BytesIO()
    gbk_stdout = io.TextIOWrapper(raw, encoding="gbk", errors="strict")
    monkeypatch.setattr(sys, "stdout", gbk_stdout)

    korean_title = "테스트 에피소드 \uc5d0 · 日本語タイトル · 🎬🔥"
    worker.emit("result", metadata={"title": korean_title, "author": "한국 채널"}, files=[])
    gbk_stdout.flush()

    line = raw.getvalue().decode("gbk").strip()
    parsed = json.loads(line)
    assert parsed["event"] == "result"
    assert parsed["metadata"]["title"] == korean_title
    assert parsed["metadata"]["author"] == "한국 채널"


def test_windows_dropfiles_payload_encoding():
    """Verify Win32 CF_HDROP DROPFILES binary structure supports Korean/Chinese UTF-16LE paths."""
    from cutvault.win_clipboard import build_dropfiles_payload

    p1 = r"C:\Users\Marvin\Downloads\LE SSERAFIM (르세라핌) 'Smart' [KNexS61fjus].mp4"
    p2 = r"C:\Users\Marvin\Downloads\G.E.M.鄧紫棋【自由的你】.mp4"
    payload = build_dropfiles_payload([p1, p2])

    pfiles, x, y, fnc, fwide = struct.unpack("<IiiII", payload[:20])
    assert (pfiles, x, y, fnc, fwide) == (20, 0, 0, 0, 1)
    decoded = payload[20:].decode("utf-16-le")
    assert decoded == f"{p1}\x00{p2}\x00\x00"


def test_store_auto_repairs_corrupted_gbk_files(tmp_path: Path):
    """Verify Store auto-heals legacy v2.0.1 mojibake paths from real files on disk."""
    from medialink.store import Store

    db_path = tmp_path / "history.sqlite3"
    job_dir = tmp_path / "job_gem"
    job_dir.mkdir()
    real_file = job_dir / "G.E.M.鄧紫棋【自由的你 Free to Be You】 [abc123].mp4"
    real_file.write_bytes(b"mp4-content")

    s1 = Store(db_path)
    s1.add({
        "id": "job_gem",
        "kind": "download",
        "status": "completed",
        "directory": str(job_dir),
        "metadata": {"title": "G.E.M.\ufffd\ufffd\ufffd Free to Be You"},
        "files": [str(job_dir / "G.E.M.\ufffd\ufffd\ufffd.mp4")],
    })
    s1.db.close()

    # Re-open Store (simulating upgrading to v2.0.4) -> should auto-repair file path & title
    s2 = Store(db_path)
    repaired = s2.get("job_gem")
    s2.db.close()
    assert repaired["files"] == [str(real_file)]
    assert "\ufffd" not in repaired["metadata"]["title"]
    assert "鄧紫棋" in repaired["metadata"]["title"]


def _write_minimal_png(path: Path, width: int = 1920, height: int = 1080) -> None:
    """Write a valid PNG header (signature + IHDR) for fast image dimension probing."""
    path.parent.mkdir(parents=True, exist_ok=True)
    ihdr_data = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    ihdr_chunk = struct.pack(">I", 13) + b"IHDR" + ihdr_data + b"\x00\x00\x00\x00"
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + ihdr_chunk)


def test_brand_kit_init_scan_manifest_import_and_security(tmp_path: Path):
    kit_dir = tmp_path / "Team_Brand_Kit"
    sample_logo = tmp_path / "Lexar_White_Logo.png"
    _write_minimal_png(sample_logo, 1200, 400)

    token = "brand-test-token"
    app = create_cutvault_app(token=token, medialink_dir=tmp_path / "ml", cutdesk_dir=tmp_path / "cd")
    headers = {"Authorization": f"Bearer {token}"}
    with TestClient(app) as client:
        # Bind & auto-init standard 5 subfolders + portable brand-kit.json
        res = client.post("/api/brand-kit/bind", headers=headers, json={"root": str(kit_dir), "init_structure": True})
        assert res.status_code == 200
        snap = res.json()
        assert snap["configured"] is True
        assert snap["exists"] is True
        assert (kit_dir / "01_片头片尾").is_dir()
        assert (kit_dir / "02_公司Logo").is_dir()
        assert (kit_dir / "brand-kit.json").is_file()

        # Import logo non-destructively
        imp = client.post("/api/brand-kit/import", headers=headers, json={"subfolder": "02_公司Logo", "paths": [str(sample_logo)]})
        assert imp.status_code == 200
        assert imp.json()["count"] == 1
        assets = imp.json()["snapshot"]["assets"]
        assert len(assets) == 1
        assert assets[0]["category"] == "logo"
        assert assets[0]["width"] == 1200
        assert assets[0]["height"] == 400
        assert assets[0]["hasAlpha"] is True

        # Save custom brand color & asset note
        mf = client.put(
            "/api/brand-kit/manifest",
            headers=headers,
            json={
                "brandName": "Lexar 剪辑规范",
                "colors": [{"id": "c1", "name": "雷克沙红", "hex": "#e60012", "note": "主色"}],
                "assetNotes": {assets[0]["relativePath"]: "深色背景专用反白版"},
            },
        )
        assert mf.status_code == 200
        assert mf.json()["manifest"]["colors"][0]["hex"] == "#E60012"
        assert mf.json()["manifest"]["colors"][0]["rgb"] == "rgb(230, 0, 18)"

        # Security: /media/brand serves file inside root, rejects outside path
        ok_resp = client.get("/media/brand", params={"path": assets[0]["path"], "t": token})
        assert ok_resp.status_code == 200
        bad_resp = client.get("/media/brand", params={"path": str(sample_logo), "t": token})
        assert bad_resp.status_code == 403


def test_project_scaffold_custom_tree_and_starter_copy(tmp_path: Path):
    from cutvault.project_scaffold import create_project_scaffold, normalize_folder_lines

    # Path traversal rejected
    with pytest.raises(ValueError):
        normalize_folder_lines(["../escape"])

    starter = tmp_path / "BaseTemplate.prproj"
    starter.write_text("<premiere/>", encoding="utf-8")
    out_parent = tmp_path / "Projects"
    out_parent.mkdir()

    res = create_project_scaffold(
        parent_dir=str(out_parent),
        project_name="新品发布_主TVC",
        folder_lines="01_原片/A机\n02_音频/BGM\n04_工程/PR\n05_输出",
        date_prefix="compact",
        starter_source=str(starter),
        starter_target_subfolder="04_工程/PR",
    )
    proj_root = Path(res["projectRoot"])
    assert proj_root.is_dir()
    assert (proj_root / "01_原片" / "A机").is_dir()
    assert (proj_root / "02_音频" / "BGM").is_dir()
    assert (proj_root / "04_工程" / "PR" / "BaseTemplate.prproj").is_file()
    assert res["folderCount"] == 4


def test_media_tools_ffmpeg_transcode_and_extract_audio(tmp_path: Path):
    import subprocess
    import time
    from cutvault.media_tools import MediaToolService, scan_derived_files
    from medialink.worker import ffmpeg_path

    # Generate a tiny 0.4s real test video with audio using bundled FFmpeg
    src_mkv = tmp_path / "sample_clip.mkv"
    ff = ffmpeg_path()
    subprocess.run(
        [
            ff, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=red:s=320x180:d=0.4:r=24",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=0.4",
            "-c:v", "libx264", "-c:a", "aac", "-shortest", str(src_mkv),
        ],
        check=True,
    )
    assert src_mkv.is_file()

    svc = MediaToolService()
    t_mp4 = svc.submit_transcode_mp4(str(src_mkv), job_id="j1")
    t_mp3 = svc.submit_extract_audio(str(src_mkv), fmt="mp3", job_id="j1")
    t_wav = svc.submit_extract_audio(str(src_mkv), fmt="wav", job_id="j1")

    deadline = time.time() + 20
    while time.time() < deadline:
        tasks = {t["id"]: t for t in svc.list_tasks()}
        if all(tasks[tid]["status"] in ("completed", "failed") for tid in (t_mp4["id"], t_mp3["id"], t_wav["id"])):
            break
        time.sleep(0.15)

    tasks = {t["id"]: t for t in svc.list_tasks()}
    for tid in (t_mp4["id"], t_mp3["id"], t_wav["id"]):
        assert tasks[tid]["status"] == "completed", tasks[tid].get("error")
        assert Path(tasks[tid]["outputPath"]).is_file()
        assert Path(tasks[tid]["outputPath"]).stat().st_size > 1000

    derived = scan_derived_files(str(src_mkv))
    kinds = {d["kind"] for d in derived}
    assert kinds == {"mp4_h264", "audio_mp3", "audio_wav"}


def test_update_checker_semver_and_platform_assets():
    from cutvault.update_checker import is_newer_version, select_platform_asset

    assert is_newer_version("2.1.0", "2.0.4") is True
    assert is_newer_version("2.10.0", "2.2.0") is True
    assert is_newer_version("2.1.0", "2.1.0") is False
    assert is_newer_version("2.0.4", "2.1.0") is False

    assets = [
        {"name": "CutVault-2.2.0-arm64.dmg", "browser_download_url": "https://example.com/mac.dmg"},
        {"name": "CutVault-Setup-2.2.0.exe", "browser_download_url": "https://example.com/win.exe"},
    ]
    win_url, win_name = select_platform_asset(assets, "windows")
    mac_url, mac_name = select_platform_asset(assets, "macos")
    assert win_url == "https://example.com/win.exe" and win_name == "CutVault-Setup-2.2.0.exe"
    assert mac_url == "https://example.com/mac.dmg" and mac_name == "CutVault-2.2.0-arm64.dmg"


def test_sound_chinese_translation_and_caf_preview_transcoding(tmp_path: Path):
    import subprocess
    from cutvault.audio_preview import AudioPreviewCache
    from cutvault.sound_library import _probe_audio_brief
    from cutvault.sound_translator import translate_sound_name
    from medialink.worker import ffmpeg_path

    # 1. Apple curated SFX translation
    t1, ok1 = translate_sound_name("Body Hit 03")
    assert ok1 and t1 == "击打身体 03"
    t2, ok2 = translate_sound_name("Footsteps Bare Run 01")
    assert ok2 and "跑步脚步声" in t2 and "赤脚" in t2

    # 2. Custom imported English SFX translation (including parenthetical qualifiers)
    t3, ok3 = translate_sound_name("Aggressive Transition - 01")
    assert ok3 and "激进转场" in t3
    t4, ok4 = translate_sound_name("Whoosh 21 (right-left, airy)")
    assert ok4 and "呼啸掠过" in t4 and "右到左" in t4 and "空气感" in t4

    # 3. Already-Chinese names stay completely untouched
    t5, ok5 = translate_sound_name("敲门声_清脆版01")
    assert not ok5 and t5 == "敲门声_清脆版01"

    # 4. Real CAF/AIFF preview transcoding + CAF duration probing via bundled FFmpeg
    ff = ffmpeg_path()
    caf_file = tmp_path / "Body Hit Test.caf"
    subprocess.run(
        [
            ff, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "sine=frequency=520:duration=0.45",
            "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16be", str(caf_file),
        ],
        check=True,
    )
    dur, sr, ch = _probe_audio_brief(caf_file)
    assert dur is not None and 0.35 <= dur <= 0.60
    assert sr == 48000 and ch == 2

    cache = AudioPreviewCache(tmp_path / "preview_cache")
    playable, media_type = cache.resolve_playable(caf_file)
    assert media_type == "audio/wav"
    assert playable.is_file() and playable.stat().st_size > 1000
    assert playable.read_bytes()[:4] == b"RIFF"
