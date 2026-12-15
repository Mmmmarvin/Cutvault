import json
import os
from pathlib import Path
import queue
import signal
import subprocess
import sys
import threading
import time
import uuid
from .store import now

TERMINAL = {'completed', 'failed', 'cancelled', 'interrupted', 'duplicate'}


class Manager:
    def __init__(self, store, command=None):
        self.store = store
        self.command = command or ([sys.executable] if getattr(sys, 'frozen', False) else [sys.executable, '-m', 'medialink'])
        self.queue = queue.Queue()
        self.lock = threading.RLock()
        self.processes = {}
        self.stopping = False
        self.douyin_cookies = []
        self.sessions = {}
        self.info_cache = {}
        self.cooldowns = {}
        self.browser_media = {}
        self.thread = threading.Thread(target=self.loop, daemon=True)
        self.thread.start()

    def submit(self, kind, url, platform, quality='best', metadata=None, share_text=''):
        with self.lock:
            if self.stopping:
                raise ValueError('服务正在关闭')
            if kind == 'convert':
                from .ncm import source_details, QUALITIES
                if quality not in QUALITIES:
                    raise ValueError('无效转换音质')
                metadata = source_details(url)
                url = metadata['source_path']
            jobs = self.store.all()
            for j in jobs:
                if kind == 'convert' and j.get('metadata', {}).get('media_id') != metadata['media_id']:
                    continue
                same_media = kind == 'download' and metadata and metadata.get('media_id') and j.get('metadata', {}).get('media_id') == metadata['media_id'] and j.get('metadata', {}).get('extractor') == metadata.get('extractor')
                if j['kind'] == kind and (j['url'] == url or same_media) and j['quality'] == quality and j.get('metadata',{}).get('selection') == (metadata or {}).get('selection') and j['status'] in ('queued', 'running', 'cancelling'):
                    return j
            if kind in ('download', 'convert'):
                for j in jobs:
                    if kind == 'convert' and j.get('metadata', {}).get('media_id') != metadata['media_id']:
                        continue
                    same_media = metadata and metadata.get('media_id') and j.get('metadata', {}).get('media_id') == metadata['media_id'] and j.get('metadata', {}).get('extractor') == metadata.get('extractor')
                    if j['kind'] == kind and (j['url'] == url or same_media) and j['quality'] == quality and j.get('metadata',{}).get('selection') == (metadata or {}).get('selection') and j['status'] == 'completed' and j.get('files') and all(Path(p).is_file() for p in j['files']):
                        return j
            job_id = uuid.uuid4().hex
            directory = str(Path(self.store.setting('directory')) / job_id) if kind == 'download' else ''
            if kind == 'convert':
                directory = str(Path(self.store.setting('directory')) / 'NCM转MP3' / job_id)
            job = dict(id=job_id, kind=kind, url=url, platform=platform, quality=quality,
                       status='queued', metadata=metadata or {}, files=[], directory=directory,
                       created_at=now(), updated_at=now(), progress={}, error='', warning='', share_text=share_text, resolved_url='', error_code='')
            self.store.add(job)
            self.queue.put(job_id)
            return job

    @staticmethod
    def kill(proc, force=False):
        try:
            if os.name == 'nt':
                if force:
                    subprocess.run(
                        ['taskkill', '/F', '/T', '/PID', str(proc.pid)],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
                    )
                else:
                    proc.terminate()
            else:
                os.killpg(proc.pid, signal.SIGKILL if force else signal.SIGTERM)
        except (ProcessLookupError, OSError):
            pass

    def cancel(self, job_id):
        with self.lock:
            job = self.store.get(job_id)
            if not job or job['status'] in TERMINAL:
                return job
            proc = self.processes.get(job_id)
            self.store.update(job_id, status='cancelling' if proc else 'cancelled')
            if proc:
                self.kill(proc)
                def enforce():
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        self.kill(proc, force=True)
                threading.Thread(target=enforce, daemon=True).start()
            return self.store.get(job_id)

    def loop(self):
        while True:
            job_id = self.queue.get()
            try:
                if job_id is None:
                    return
                self.execute(job_id)
            except Exception as e:
                if job_id:
                    self.store.update(job_id, status='failed', error=str(e))
            finally:
                self.queue.task_done()

    def execute(self, job_id):
        with self.lock:
            job = self.store.get(job_id)
            if self.stopping or job['status'] != 'queued':
                return
            remaining = self.cooldowns.get(job['platform'], 0) - time.time()
            if remaining > 0:
                self.store.update(job_id, status='failed', error=f'该平台正在等待访问恢复，请 {int(remaining)+1} 秒后重试。', error_code='cooldown', retry_after=self.cooldowns[job['platform']])
                return
            if job['directory']:
                Path(job['directory']).mkdir(parents=True, exist_ok=False)
            self.store.update(job_id, status='running')
            cmd = self.command + ['--worker', job['kind'], '--url', job['url'], '--directory', job['directory'], '--quality', job['quality']]
            if job['kind'] == 'convert':
                cmd += ['--source-signature', json.dumps(job['metadata']['source_signature'])]
            session = self.douyin_cookies if job['platform'] == '抖音' else self.sessions.get(job['platform'], [])
            selection = job.get('metadata', {}).get('selection')
            media_key = job['url'] + '#' + selection['id'] if selection else job['url']
            media = self.browser_media.get(media_key)
            cached = self.info_cache.get(job['url'])
            cached_info = cached[1] if cached and time.time()-cached[0]<900 and not media else None
            selection = job.get('metadata', {}).get('selection')
            if selection:
                cmd += ['--selection', json.dumps(selection)]
            if session or media or cached_info:
                cmd.append('--session-stdin')
            worker_env = os.environ.copy()
            worker_env['PYTHONUTF8'] = '1'
            worker_env['PYTHONIOENCODING'] = 'utf-8'
            popen_kwargs = dict(
                stdin=subprocess.PIPE if (session or media or cached_info) else subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding='utf-8',
                errors='replace',
                env=worker_env,
            )
            if os.name == 'nt':
                popen_kwargs['creationflags'] = getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0) | getattr(subprocess, 'CREATE_NO_WINDOW', 0)
            else:
                popen_kwargs['start_new_session'] = True
            proc = subprocess.Popen(cmd, **popen_kwargs)
            self.processes[job_id] = proc
            if session or media or cached_info:
                try:
                    proc.stdin.write(json.dumps({'cookies': session, 'browser_media': media, 'cached_info': cached_info}))
                    proc.stdin.close()
                except BrokenPipeError:
                    pass
        result, error, last_progress = None, '', 0
        error_code, error_detail, cooldown = '', '', 0
        started = time.monotonic()
        timed_out = threading.Event()
        # A stalled extractor must not block the whole queue forever.
        def timeout():
            timed_out.set()
            self.kill(proc, force=True)
        watchdog = threading.Timer(180 if job['kind'] == 'inspect' else 21600, timeout)
        watchdog.daemon = True
        watchdog.start()
        try:
            for line in proc.stdout:
                try:
                    event = json.loads(line)
                except (ValueError, TypeError):
                    continue
                kind = event.get('event')
                if kind == 'result':
                    result = event
                elif kind == 'cache':
                    with self.lock:
                        cached = (time.time(), event['info'])
                        self.info_cache[job['url']] = cached
                        resolved = self.store.get(job_id).get('resolved_url')
                        if resolved:
                            self.info_cache[resolved] = cached
                elif kind == 'resolved':
                    self.store.update(job_id, resolved_url=event['url'])
                elif kind == 'error':
                    error = event.get('message', '未知错误')
                    error_code = event.get('code', '')
                    error_detail = event.get('detail', '')
                    cooldown = min(int(event.get('cooldown') or 0), 3600)
                elif kind == 'warning':
                    self.store.update(job_id, warning=event.get('message', ''))
                elif kind == 'progress' and time.monotonic() - last_progress > .4:
                    self.store.update(job_id, progress=event)
                    last_progress = time.monotonic()
            code = proc.wait()
        finally:
            watchdog.cancel()
            proc.stdout.close()
            if proc.poll() is None:
                self.kill(proc, force=True)
                proc.wait()
        with self.lock:
            self.processes.pop(job_id, None)
            if self.store.get(job_id)['status'] == 'cancelling':
                self.store.update(job_id, status='cancelled', error='任务已取消，已有文件片段保留。')
            elif code == 0 and result:
                self.store.update(job_id, status='completed', metadata=result['metadata'], files=result.get('files', []), progress={'phase': 'finished'})
            else:
                message = '任务超时，请检查网络后重试。' if timed_out.is_set() else error or f'下载进程异常退出（{code}）'
                self.info_cache.pop(job['url'], None)
                self.info_cache.pop(self.store.get(job_id).get('resolved_url'), None)
                if cooldown:
                    self.cooldowns[job['platform']] = time.time() + cooldown
                self.store.update(job_id, status='failed', error=message, error_code=error_code, error_detail=error_detail, retry_after=self.cooldowns.get(job['platform'], 0))

    def close(self):
        with self.lock:
            self.stopping = True
            self.douyin_cookies = []
            self.browser_media = {}
            self.sessions = {}
            self.info_cache = {}
            self.cooldowns = {}
            for job in self.store.all():
                if job['status'] not in TERMINAL:
                    self.cancel(job['id'])
            self.queue.put(None)
        self.thread.join(timeout=5)
