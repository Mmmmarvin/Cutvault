"""Disposable yt-dlp process. Parent owns cancellation and persistence."""
import json
import os
import sys
import shutil
from pathlib import Path


def emit(event, **values):
    # Use ensure_ascii=True so Windows GBK/cp936 stdout pipes never fail on Korean/Japanese/Emoji titles.
    print(json.dumps({'event': event, **values}, ensure_ascii=True), flush=True)


class Logger:
    def __init__(self, cookies=()): self.cookies = cookies
    def debug(self, msg):
        pass
    def info(self, msg):
        pass
    def warning(self, msg):
        from .sessions import redact
        emit('warning', message=redact(msg, self.cookies))
    def error(self, msg):
        pass


def ffmpeg_path():
    override = os.environ.get('MEDIALINK_FFMPEG')
    if override:
        return override
    if getattr(sys, 'frozen', False):
        exe_name = 'ffmpeg.exe' if os.name == 'nt' else 'ffmpeg'
        candidate = Path(sys._MEIPASS) / 'bin' / exe_name
        if candidate.exists():
            return str(candidate)
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def metadata(info):
    formats = info.get('formats') or []
    heights = sorted({int(f['height']) for f in formats if f.get('height') and f.get('vcodec') != 'none'}, reverse=True)
    thumb = info.get('thumbnail')
    return {
        'media_id': str(info.get('id') or ''),
        'extractor': str(info.get('extractor_key') or info.get('extractor') or ''),
        'title': str(info.get('title') or '未命名视频'),
        'author': str(info.get('uploader') or info.get('creator') or info.get('channel') or '未知作者'),
        'duration': info.get('duration'),
        'thumbnail': thumb if isinstance(thumb, str) and thumb.startswith('https://') else None,
        'heights': heights,
        'webpage_url': info.get('webpage_url'),
        'resource_note': '使用 yt-dlp 可访问的原始资源；是否带水印由平台返回内容决定。',
    }


def entry_key(entry):
    import hashlib
    from urllib.parse import urlsplit
    paths=sorted({urlsplit(f.get('url','')).path for f in entry.get('formats',[]) if f.get('url')})
    signature=[str(entry.get('id','')),entry.get('title'),entry.get('duration'),paths]
    return hashlib.sha256(json.dumps(signature,ensure_ascii=False,sort_keys=True).encode()).hexdigest()[:24]


def expand_product_manifest(info, ydl):
    """AmazonStore may label a master HLS manifest as an ordinary HTTP file."""
    from urllib.parse import urlsplit
    from yt_dlp.extractor.common import InfoExtractor
    formats = info.get('formats') or ([{'url': info['url']}] if info.get('url') else [])
    manifests = [f for f in formats if urlsplit(f.get('url', '')).path.lower().endswith('.m3u8')]
    if not manifests:
        return info
    expanded = [f for f in formats if f not in manifests]
    ie = InfoExtractor(ydl)
    for f in manifests:
        expanded.extend(ie._extract_m3u8_formats(f['url'], str(info.get('id', 'product')), 'mp4',
                        m3u8_id='product-hls', headers=f.get('http_headers') or info.get('http_headers') or {}))
    if not expanded:
        raise ValueError('商品视频清单没有可用的非受保护格式')
    # Drop previously selected HTTP format fields, so quality is selected afresh.
    clean = {k: info[k] for k in ('id','title','thumbnail','duration','uploader','webpage_url','extractor_key','extractor') if k in info}
    return {**clean, 'formats': expanded}


def prefer_clean_formats(formats):
    """Only prefer explicitly labelled clean resources; never infer or erase pixels."""
    def clean(f):
        note = str(f.get('format_note') or '').lower().replace('-', ' ')
        return f.get('has_watermark') is False or any(x in note for x in ('no watermark', 'without watermark', 'watermark free', '无水印'))
    explicit = [f for f in formats if f.get('vcodec') != 'none' and clean(f)]
    return [f for f in formats if f in explicit or f.get('vcodec') == 'none'] if explicit else formats


def run(kind, url, directory, quality, cookies=(), browser_media=None, selection=None, cached_info=None):
    import yt_dlp
    def progress(d):
        total = d.get('total_bytes') or d.get('total_bytes_estimate') or 0
        emit('progress', downloaded=d.get('downloaded_bytes') or 0, total=total,
             speed=d.get('speed'), eta=d.get('eta'), phase=d.get('status'))

    node_exe = 'node.exe' if os.name == 'nt' else 'node'
    node_candidate = Path(sys._MEIPASS) / 'bin' / node_exe if getattr(sys, 'frozen', False) else None
    node = str(node_candidate) if (node_candidate and node_candidate.exists()) else shutil.which('node')
    options = dict(noplaylist=True, quiet=True, no_warnings=False, logger=Logger(cookies),
                   socket_timeout=20, retries=3, fragment_retries=3, extractor_retries=2,
                   playlistend=30, cachedir=False, ffmpeg_location=ffmpeg_path())
    if node:
        options['js_runtimes'] = {'node': {'path': node}}
    if kind == 'download':
        selector = 'bv*+ba/b' if quality == 'best' else f'bv*[height<={int(quality)}]+ba/b[height<={int(quality)}]'
        options.update(format=selector, paths={'home': directory},
                       outtmpl='%(title).120B [%(id)s].%(ext)s',
                       windowsfilenames=True, overwrites=False, continuedl=True,
                       progress_hooks=[progress],
                       postprocessor_hooks=[lambda d: emit('progress', phase='processing')],
                       merge_output_format='mp4/mkv')
    from urllib.parse import urlsplit
    from .douyin import allowed_host, resolve, cookie_jar, friendly_error, browser_info
    is_douyin = allowed_host(urlsplit(url).hostname)
    from .platforms import platform_for, COMMERCE, commerce_info
    from .sessions import cookie_jar as platform_cookies, failure, redact
    platform = platform_for(url)
    try:
        if platform == '微信视频号':
            raise ValueError('视频号暂未支持：目前只能识别分享入口，尚无可用的视频下载适配器。不能把预览网页当作视频文件；本版不注入微信或解密缓存。')
        browser_result = browser_info(browser_media, url) if is_douyin and browser_media else None
        if platform in COMMERCE and browser_media:
            browser_result = commerce_info(browser_media, url)
        if is_douyin:
            url = browser_result['webpage_url'] if browser_result else resolve(url, cookies)
            emit('resolved', url=url)
        if platform == '小红书':
            from .xiaohongshu import resolve as resolve_note, browser_info as note_browser_info
            url = resolve_note(url, cookies)
            emit('resolved', url=url)
            if browser_media:
                browser_result = note_browser_info(browser_media, url)
        with yt_dlp.YoutubeDL(options) as ydl:
            if is_douyin:
                for cookie in cookie_jar(cookies):
                    ydl.cookiejar.set_cookie(cookie)
            elif platform and cookies:
                for cookie in platform_cookies(cookies, platform):
                    ydl.cookiejar.set_cookie(cookie)
            if kind == 'download':
                base_selector = ydl.build_format_selector(selector)
                ydl.format_selector = lambda ctx: base_selector({**ctx, 'formats': prefer_clean_formats(ctx['formats'])})
            info = ydl.process_ie_result(browser_result, download=False) if browser_result else cached_info or ydl.extract_info(url, download=False)
            if not info: raise ValueError('平台没有返回视频信息')
            if info.get('_type') in ('playlist','multi_video') or 'entries' in info:
                if platform not in COMMERCE | {'X','Facebook'}: raise ValueError('请使用单条视频链接；暂不支持合集、主页或播放列表')
                entries = [e for e in info.get('entries', []) if e][:30]
                if not cached_info and hasattr(ydl,'sanitize_info'): emit('cache',info=ydl.sanitize_info(info))
                if selection:
                    matches = [e for e in entries if entry_key(e) == selection.get('id')]
                    if len(matches) != 1: raise ValueError('视频列表发生变化，请重新解析并选择视频')
                    info = matches[0]
                elif kind == 'inspect':
                    choices = [dict(id=entry_key(e),title=str(e.get('title') or f'视频 {i+1}'),duration=e.get('duration')) for i,e in enumerate(entries)]
                    if not choices: raise ValueError('商品或帖子没有返回可用视频')
                    emit('result',metadata={**metadata(info),'entries':choices,'resource_note':'页面含多个视频，请选择一个后继续解析。'},files=[])
                    return 0
                else: raise ValueError('请先选择页面中的具体视频')
            elif selection and entry_key(info) != selection.get('id'):
                raise ValueError('页面视频发生变化，请重新解析')
            if platform in COMMERCE:
                info = ydl.process_ie_result(expand_product_manifest(info, ydl), download=False)
            if info.get('is_live'):
                raise ValueError('暂不支持直播，请使用已发布的视频链接')
            if platform == '小红书' and not cached_info and not browser_result:
                emit('cache', info=ydl.sanitize_info(info))
            files = []
            if kind == 'download':
                info = ydl.process_ie_result(info, download=True)
                files = [str(p) for p in Path(directory).iterdir()
                         if p.is_file() and p.suffix.lower() in {'.mp4', '.mkv', '.webm', '.mov', '.m4v', '.flv', '.ts', '.avi'}]
                if not files:
                    raise ValueError('下载器没有生成可确认的视频文件；已保留现有文件')
            result_meta = metadata(info)
            if selection:
                result_meta['selection'] = selection
                result_meta['media_id'] = selection['id']
            if browser_result:
                result_meta['resource_note'] = '网页提供的当前视频资源；仅列出已取得的画质，不保证无水印。'
            emit('result', metadata=result_meta, files=files)
        return 0
    except Exception as e:
        code, message = friendly_error(e, is_douyin)
        cooldown = 0
        if not is_douyin: code, message, cooldown = failure(e, platform)
        emit('error', code=code, message=redact(message,cookies), detail=redact(e,cookies), cooldown=cooldown)
        return 1
