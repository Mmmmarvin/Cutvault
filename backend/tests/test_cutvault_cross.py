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


def test_cache_scanner_and_whitelist_safety(tmp_path: Path):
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
    child_names = [c["name"] for c in root_node["children"]]
    assert child_names == ["01. BUBBLES", "04. CLICKS", "SFX For Transitions"]

    # Nested folder check
    trans_node = root_node["children"][2]
    assert trans_node["children"][0]["name"] == "Whooshes"
    assert trans_node["children"][0]["count"] == 1

    # Smart category & folder filter
    clicks_dir = str((sfx_root / "04. CLICKS").resolve())
    q_folder = svc.query(folder=clicks_dir)
    assert q_folder["matched"] == 2
    assert all(i["category"] == "点击按键" for i in q_folder["items"])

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
        assert data["version"] == "2.0.4"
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
