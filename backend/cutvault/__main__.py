"""Unified CLI & Server entry point for CutVault v2.0 (macOS + Windows)."""

from __future__ import annotations

import argparse
import json
import os
import secrets
import signal
import socket
import sys
import threading
import time
from pathlib import Path

from .paths import cutdesk_data_dir, medialink_data_dir


def _acquire_instance_lock(lock_path: Path):
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fp = open(lock_path, "a+")
    try:
        if os.name == "nt":
            import msvcrt
            fp.seek(0)
            msvcrt.locking(fp.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except (BlockingIOError, OSError):
        fp.close()
        raise SystemExit("该数据目录已有 CutVault / MediaLink 实例正在运行")
    return fp


def _watch_parent_process(parent_pid: int) -> None:
    def _loop() -> None:
        while True:
            time.sleep(1.5)
            alive = True
            if os.name == "nt":
                try:
                    import ctypes
                    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
                    handle = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, parent_pid)
                    if not handle:
                        alive = False
                    else:
                        code = ctypes.c_ulong()
                        ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
                        ctypes.windll.kernel32.CloseHandle(handle)
                        if code.value != 259:  # STILL_ACTIVE
                            alive = False
                except Exception:
                    pass
            else:
                if os.getppid() != parent_pid:
                    alive = False
            if not alive:
                os.kill(os.getpid(), signal.SIGTERM)
                return

    threading.Thread(target=_loop, daemon=True).start()


def main() -> None:
    # Enforce UTF-8 stdio on Windows so non-GBK characters (Korean/Japanese/Emoji) never crash.
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        try:
            if stream and hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    parser = argparse.ArgumentParser(description="CutVault Unified Local Engine")
    # Worker passthrough flags (used by MediaLink Manager subprocesses)
    parser.add_argument("--worker", choices=["inspect", "download", "convert"])
    parser.add_argument("--source-signature")
    parser.add_argument("--url")
    parser.add_argument("--selection")
    parser.add_argument("--session-stdin", action="store_true")
    parser.add_argument("--directory", default="")
    parser.add_argument("--quality", default="best")

    # Server flags
    parser.add_argument("--ready-file")
    parser.add_argument("--parent-pid", type=int)
    parser.add_argument("--data-dir", default="")
    parser.add_argument("--cutdesk-dir", default="")
    parser.add_argument("--renderer-dir", default="")
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()

    if args.worker:
        if args.worker == "convert":
            from medialink.ncm import run as convert_ncm
            expected = json.loads(args.source_signature) if args.source_signature else None
            sys.exit(convert_ncm(args.url, args.directory, args.quality, expected))
        from medialink.worker import run as run_worker
        session = json.load(sys.stdin) if args.session_stdin else {}
        sys.exit(
            run_worker(
                args.worker,
                args.url,
                args.directory,
                args.quality,
                session.get("cookies", []),
                session.get("browser_media"),
                json.loads(args.selection) if args.selection else None,
                session.get("cached_info"),
            )
        )

    ml_dir = medialink_data_dir(args.data_dir or None)
    cd_dir = cutdesk_data_dir(args.cutdesk_dir or None)
    lock_handle = _acquire_instance_lock(ml_dir / "instance.lock")

    import uvicorn
    from .app import create_cutvault_app

    token = os.environ.get("CUTVAULT_TOKEN") or os.environ.get("MEDIALINK_TOKEN") or secrets.token_urlsafe(32)
    sock = socket.socket()
    sock.bind(("127.0.0.1", args.port))
    sock.listen(128)
    port = sock.getsockname()[1]

    app = create_cutvault_app(
        token=token,
        medialink_dir=ml_dir,
        cutdesk_dir=cd_dir,
        renderer_dir=args.renderer_dir or None,
    )
    ready = {"url": f"http://127.0.0.1:{port}/#token={token}", "port": port}
    if args.ready_file:
        target = Path(args.ready_file)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(ready), encoding="utf-8")
        try:
            os.chmod(target, 0o600)
        except OSError:
            pass
    else:
        print("CutVault Local Engine:", ready["url"], flush=True)

    if args.parent_pid:
        _watch_parent_process(args.parent_pid)

    try:
        uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False)).run(sockets=[sock])
    finally:
        app.state.manager.close()
        sock.close()
        try:
            lock_handle.close()
        except OSError:
            pass


if __name__ == "__main__":
    main()
