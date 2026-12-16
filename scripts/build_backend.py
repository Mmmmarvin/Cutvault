"""Cross-platform PyInstaller builder for CutVault v2.0 backend (macOS & Windows)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import imageio_ffmpeg

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
RENDERER = ROOT / "desktop" / "renderer"
DIST_OUT = ROOT / "dist-backend"
WORK_DIR = ROOT / ".build-backend"


def main() -> None:
    is_win = os.name == "nt"
    sep = ";" if is_win else ":"
    exe_ext = ".exe" if is_win else ""

    ffmpeg_src = Path(imageio_ffmpeg.get_ffmpeg_exe())
    node_src = os.environ.get("CUTVAULT_NODE") or shutil.which("node")
    if not node_src:
        raise SystemExit("构建需要 Node.js 20+，请安装后重试。")

    if DIST_OUT.exists():
        shutil.rmtree(DIST_OUT)
    if WORK_DIR.exists():
        shutil.rmtree(WORK_DIR)
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    bin_stage = WORK_DIR / "bin"
    bin_stage.mkdir(parents=True, exist_ok=True)

    staged_ffmpeg = bin_stage / f"ffmpeg{exe_ext}"
    staged_node = bin_stage / f"node{exe_ext}"
    shutil.copy2(ffmpeg_src, staged_ffmpeg)
    shutil.copy2(node_src, staged_node)

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onedir",
        "--python-option", "X utf8",
        "--name", "cutvault-server",
        "--distpath", str(DIST_OUT),
        "--workpath", str(WORK_DIR / "pyi"),
        "--specpath", str(WORK_DIR),
        "--paths", str(BACKEND),
        "--add-data", f"{RENDERER}{sep}renderer",
        "--add-binary", f"{staged_ffmpeg}{sep}bin",
        "--add-binary", f"{staged_node}{sep}bin",
        "--collect-all", "yt_dlp",
        "--collect-all", "yt_dlp_ejs",
        "--collect-all", "certifi",
        "--collect-all", "Cryptodome",
        "--collect-all", "mutagen",
        "--collect-all", "pypinyin",
        "--hidden-import", "uvicorn.logging",
        "--hidden-import", "uvicorn.loops.auto",
        "--hidden-import", "uvicorn.protocols.http.h11_impl",
        "--hidden-import", "uvicorn.lifespan.on",
        str(BACKEND / "launcher.py"),
    ]
    print("Running:", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, cwd=ROOT)
    out_exe = DIST_OUT / "cutvault-server" / f"cutvault-server{exe_ext}"
    if not out_exe.exists():
        raise SystemExit(f"Expected output binary not found: {out_exe}")
    print(f"Backend built successfully: {out_exe}", flush=True)


if __name__ == "__main__":
    main()
