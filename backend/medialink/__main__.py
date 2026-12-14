import argparse
import json
import os
from pathlib import Path
import secrets
import socket
import sys


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--worker', choices=['inspect', 'download', 'convert'])
    parser.add_argument('--source-signature')
    parser.add_argument('--url')
    parser.add_argument('--selection')
    parser.add_argument('--session-stdin', action='store_true')
    parser.add_argument('--directory', default='')
    parser.add_argument('--quality', default='best')
    parser.add_argument('--ready-file')
    parser.add_argument('--parent-pid', type=int)
    parser.add_argument('--data-dir', default=str(Path.home() / 'Library/Application Support/MediaLink Lab'))
    parser.add_argument('--port', type=int, default=0)
    args = parser.parse_args()
    if args.worker:
        if args.worker == 'convert':
            from .ncm import run as convert_ncm
            expected = json.loads(args.source_signature) if args.source_signature else None
            sys.exit(convert_ncm(args.url, args.directory, args.quality, expected))
        from .worker import run
        session = json.load(sys.stdin) if args.session_stdin else {}
        sys.exit(run(args.worker, args.url, args.directory, args.quality, session.get('cookies', []), session.get('browser_media'), json.loads(args.selection) if args.selection else None, session.get('cached_info')))
    import fcntl
    Path(args.data_dir).mkdir(parents=True, exist_ok=True)
    instance_lock = open(Path(args.data_dir) / 'instance.lock', 'a')
    try:
        fcntl.flock(instance_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit('该数据目录已有 MediaLink Lab 实例运行')
    import uvicorn
    from .server import create_app
    token = os.environ.get('MEDIALINK_TOKEN') or secrets.token_urlsafe(32)
    sock = socket.socket()
    sock.bind(('127.0.0.1', args.port))
    sock.listen(128)
    port = sock.getsockname()[1]
    app = create_app(args.data_dir, token)
    ready = {'url': f'http://127.0.0.1:{port}/#token={token}'}
    if args.ready_file:
        target = Path(args.ready_file)
        with target.open('x') as f:
            os.chmod(target, 0o600)
            json.dump(ready, f)
    else:
        print('浏览器访问：' + ready['url'], flush=True)
    if args.parent_pid:
        import threading
        import time
        import signal
        def watch_parent():
            while True:
                time.sleep(1)
                if os.getppid() != args.parent_pid:
                    os.kill(os.getpid(), signal.SIGTERM)
                    return
        threading.Thread(target=watch_parent, daemon=True).start()
    try:
        uvicorn.Server(uvicorn.Config(app, log_level='warning', access_log=False)).run(sockets=[sock])
    finally:
        app.state.manager.close()
        sock.close()


if __name__ == '__main__':
    main()
