import hmac
import os
from pathlib import Path
from contextlib import asynccontextmanager
import shutil
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from .links import extract, normalize, missing_link_message
from .manager import Manager
from .store import Store


class ShareInput(BaseModel):
    text: str = Field(min_length=1, max_length=50000)


class DownloadInput(BaseModel):
    source_id: str
    quality: str = 'best'


class DouyinSessionInput(BaseModel):
    job_id: str
    cookies: list[dict] = Field(max_length=200)
    media: dict | None = None


class CookieImportInput(BaseModel):
    job_id: str
    cookie_text: str = Field(max_length=2_000_000)


class SelectInput(BaseModel):
    source_id: str
    media_id: str = Field(min_length=1,max_length=200)


class SettingsInput(BaseModel):
    directory: str = Field(min_length=1, max_length=4096)


class ConvertInput(BaseModel):
    paths: list[str] = Field(min_length=1, max_length=50)
    quality: str = 'auto'


def create_app(data_dir, token, command=None):
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    store = Store(data_dir / 'history.sqlite3')
    if not store.setting('directory'):
        store.setting('directory', str(Path.home() / 'Downloads' / 'MediaLink Lab'))
    manager = Manager(store, command)

    @asynccontextmanager
    async def lifespan(app):
        yield
        manager.close()
        try:
            store.db.close()
        except Exception:
            pass

    app = FastAPI(title='MediaLink Lab', docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.store, app.state.manager = store, manager

    from fastapi.exceptions import RequestValidationError
    @app.exception_handler(RequestValidationError)
    async def invalid_input(request, exc):
        # Never reflect raw cookie-file input in a validation error.
        return JSONResponse({'detail':'请求格式不正确或内容过长'},422)

    @app.middleware('http')
    async def local_security(request: Request, call_next):
        host = request.headers.get('host', '').split(':')[0]
        if host not in ('127.0.0.1', 'localhost', 'testserver'):
            return JSONResponse({'detail': '无效主机'}, 403)
        if request.url.path.startswith('/api/'):
            auth = request.headers.get('authorization', '')
            if not hmac.compare_digest(auth, 'Bearer ' + token):
                return JSONResponse({'detail': '本地会话未授权，请重新打开应用'}, 401)
            origin = request.headers.get('origin')
            if origin and origin != str(request.base_url).rstrip('/'):
                return JSONResponse({'detail': '禁止跨站请求'}, 403)
        response = await call_next(request)
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['Cache-Control'] = 'no-store'
        response.headers['Content-Security-Policy'] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' https: data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"
        return response

    @app.get('/api/state')
    def state():
        directory = store.setting('directory')
        existing = Path(directory)
        while not existing.exists() and existing != existing.parent:
            existing = existing.parent
        try:
            free = shutil.disk_usage(existing).free
        except OSError:
            free = None
        import yt_dlp.version
        return dict(jobs=store.all(), directory=directory, free_bytes=free,
                    version='2.2.0', extractor_version=yt_dlp.version.__version__, sessions=list(manager.sessions), cooldowns=manager.cooldowns)

    @app.post('/api/inspect')
    def inspect(body: ShareInput):
        links, rejected = extract(body.text)
        if not links:
            raise HTTPException(400, missing_link_message(body.text))
        if len(links) > 50:
            raise HTTPException(400, '每批最多 50 个链接')
        return {'jobs': [manager.submit('inspect', **link, share_text=body.text) for link in links], 'rejected': rejected}

    @app.post('/api/download')
    def download(body: DownloadInput):
        source = store.get(body.source_id)
        if not source or source['kind'] != 'inspect' or source['status'] != 'completed':
            raise HTTPException(400, '请先完成视频解析')
        if source['metadata'].get('entries'): raise HTTPException(400, '请先选择页面中的具体视频')
        heights = [str(h) for h in source['metadata'].get('heights', [])]
        if body.quality != 'best' and body.quality not in heights:
            raise HTTPException(400, '请选择解析结果提供的清晰度')
        job = manager.submit('download', source.get('resolved_url') or source['url'], source['platform'], body.quality, source['metadata'])
        return {'job': job, 'reused': job['status'] == 'completed'}

    @app.post('/api/convert-ncm')
    def convert_ncm(body: ConvertInput):
        from .ncm import QUALITIES
        if body.quality not in QUALITIES:
            raise HTTPException(400, '请选择自动、320 kbps 或 192 kbps')
        jobs, rejected = [], []
        for path in dict.fromkeys(body.paths):
            try:
                if len(path) > 4096:
                    raise ValueError('文件路径过长')
                jobs.append(manager.submit('convert', path, 'NCM → MP3', body.quality))
            except (ValueError, OSError) as error:
                rejected.append({'path': path, 'error': str(error)})
        return {'jobs': jobs, 'rejected': rejected}

    @app.post('/api/jobs/{job_id}/cancel')
    def cancel(job_id: str):
        if not store.get(job_id):
            raise HTTPException(404, '任务不存在')
        return manager.cancel(job_id)

    @app.post('/api/jobs/{job_id}/retry')
    def retry(job_id: str):
        source = store.get(job_id)
        if not source:
            raise HTTPException(404, '任务不存在')
        if source['status'] not in ('failed', 'cancelled', 'interrupted'):
            raise HTTPException(409, '只有失败、取消或中断的任务可以重试')
        try:
            return manager.submit(source['kind'], source['url'], source['platform'], source['quality'], source['metadata'], source.get('share_text', ''))
        except (ValueError, OSError) as error:
            raise HTTPException(400, str(error))

    @app.post('/api/douyin-session')
    def douyin_session(body: DouyinSessionInput):
        from .douyin import cookie_jar, browser_info
        source = store.get(body.job_id)
        if not source or source['platform'] != '抖音' or source['status'] not in ('failed', 'cancelled', 'interrupted'):
            raise HTTPException(409, '请选择失败的抖音任务')
        if not body.cookies and not body.media:
            raise HTTPException(400, '网页尚未生成抖音会话。请先正常打开视频，完成页面要求的验证后再试。')
        try:
            cookie_jar(body.cookies)
        except (ValueError, TypeError, AttributeError):
            raise HTTPException(400, '抖音会话格式无效')
        info = None
        if body.media:
            try:
                info = browser_info(body.media, source['url'])
            except (ValueError, TypeError, AttributeError):
                raise HTTPException(400, '当前网页没有与原任务匹配的直接视频资源，请等待原视频正常播放后再试。')
        with manager.lock:
            manager.douyin_cookies = body.cookies
            if info:
                manager.browser_media[source['url']] = body.media
                manager.browser_media[info['webpage_url']] = body.media
            return manager.submit(source['kind'], source['url'], source['platform'], source['quality'], source['metadata'], source.get('share_text', ''))

    @app.post('/api/select')
    def select_media(body: SelectInput):
        source=store.get(body.source_id)
        if not source or source['kind']!='inspect' or source['status']!='completed':raise HTTPException(400,'请先解析链接')
        matches=[e for e in source['metadata'].get('entries',[]) if e['id']==body.media_id]
        if len(matches)!=1:raise HTTPException(400,'视频不存在或编号不唯一')
        return manager.submit('inspect',source['url'],source['platform'],metadata={'selection':{'id':body.media_id}},share_text=source.get('share_text',''))

    @app.post('/api/xiaohongshu-session')
    def xiaohongshu_session(body: DouyinSessionInput):
        from .xiaohongshu import resolve, browser_info
        from .sessions import cookie_jar
        source = store.get(body.job_id)
        if not source or source['platform'] != '小红书' or source['status'] not in ('failed', 'cancelled', 'interrupted'):
            raise HTTPException(409, '请选择失败的小红书任务')
        try:
            cookie_jar(body.cookies, '小红书')
            target = source.get('resolved_url') or resolve(source['url'], body.cookies)
            info = browser_info(body.media or {}, target)
        except (ValueError, TypeError, AttributeError, OSError):
            raise HTTPException(400, '没有与原笔记匹配的可下载视频，请正常打开原笔记并播放后重试')
        with manager.lock:
            manager.sessions['小红书'] = body.cookies
            for address in (source['url'], target, info['webpage_url']):
                manager.browser_media[address] = body.media
                manager.info_cache.pop(address, None)
            return manager.submit(source['kind'], source['url'], source['platform'], source['quality'], source['metadata'], source.get('share_text', ''))

    @app.post('/api/session-import')
    def session_import(body: CookieImportInput):
        from .sessions import parse_netscape
        source=store.get(body.job_id)
        if not source or source['platform'] not in ('YouTube','X','Facebook') or source['status'] not in ('failed','cancelled','interrupted'):raise HTTPException(409,'请选择需要验证的失败任务')
        try: cookies=parse_netscape(body.cookie_text,source['platform'])
        except (ValueError,TypeError,AttributeError):raise HTTPException(400,'未找到有效的当前平台会话。请选择未过期的 Netscape cookies.txt 文件。')
        with manager.lock:
            manager.sessions[source['platform']]=cookies
            manager.cooldowns.pop(source['platform'],None)
            manager.info_cache.pop(source['url'],None)
            return manager.submit(source['kind'],source['url'],source['platform'],source['quality'],source['metadata'],source.get('share_text',''))

    @app.post('/api/sessions/clear')
    def clear_sessions():
        with manager.lock:
            if manager.processes:raise HTTPException(409,'请先取消或等待当前任务完成，再清除会话')
            manager.sessions.clear();manager.browser_media.clear();manager.info_cache.clear();manager.douyin_cookies=[]
        return {'cleared':True}

    @app.post('/api/product-session')
    def product_session(body: DouyinSessionInput):
        from .platforms import COMMERCE,commerce_info
        from .sessions import cookie_jar
        source=store.get(body.job_id)
        if not source or source['platform'] not in COMMERCE or source['status'] not in ('failed','cancelled','interrupted'):raise HTTPException(409,'请选择失败的商品任务')
        try:
            info=commerce_info(body.media or {},source['url'])
            cookie_jar(body.cookies,source['platform'])
        except (ValueError,TypeError,AttributeError):raise HTTPException(400,'没有与原商品匹配的可下载视频；请播放商品视频后重试。加密或仅 blob 资源暂不支持。')
        with manager.lock:
            from .worker import entry_key
            selected = {'id': entry_key(info)}
            manager.sessions[source['platform']]=body.cookies
            manager.browser_media[source['url'] + '#' + selected['id']]=body.media
            return manager.submit(source['kind'],source['url'],source['platform'],source['quality'],{'selection':selected},source.get('share_text',''))

    @app.put('/api/settings')
    def settings(body: SettingsInput):
        path = Path(body.directory).expanduser()
        if not path.is_absolute():
            raise HTTPException(400, '请使用绝对路径')
        try:
            path.mkdir(parents=True, exist_ok=True)
            if not path.is_dir() or not os.access(path, os.W_OK | os.X_OK):
                raise OSError('目录不可写')
        except OSError as e:
            raise HTTPException(400, f'无法使用此目录：{e}')
        store.setting('directory', str(path.resolve()))
        return {'directory': store.setting('directory')}

    web = Path(__file__).parent / 'web'
    if web.is_dir():
        @app.get('/')
        def index():
            return FileResponse(web / 'index.html')
        app.mount('/static', StaticFiles(directory=web), name='static')
    return app
