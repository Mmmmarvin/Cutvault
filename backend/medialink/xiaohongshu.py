"""Resolve official share links and validate a normally opened note's resources."""
import re
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.request import HTTPCookieProcessor, Request, build_opener

from .douyin import NoRedirect
from .platforms import GROUPS, host_matches, safe_url
from .sessions import cookie_jar

NOTE_PATH = re.compile(r'/(?:explore|discovery/item)/([a-fA-F0-9]{24})/?$')


def note_id(url):
    parsed = safe_url(url, ('xiaohongshu.com',))
    match = NOTE_PATH.fullmatch(parsed.path)
    return match.group(1).lower() if match else ''


def resolve(url, cookies=(), opener=None):
    """Stop at the exact note, before a later login redirect loses its identity."""
    op = opener or build_opener(NoRedirect(), HTTPCookieProcessor(cookie_jar(cookies, '小红书')))
    seen = set()
    for _ in range(6):
        parsed = safe_url(url, GROUPS['小红书'])
        if host_matches(parsed.hostname, ('xiaohongshu.com',)) and note_id(url):
            return urlunsplit(('https', 'www.xiaohongshu.com', parsed.path, parsed.query, ''))
        if url in seen:
            raise ValueError('小红书短链接出现循环跳转，请重新复制分享链接')
        seen.add(url)
        try:
            response = op.open(Request(url), timeout=15)
        except HTTPError as error:
            response = error
        try:
            if response.code in (301, 302, 303, 307, 308) and response.headers.get('Location'):
                url = urljoin(url, response.headers['Location'])
                continue
            if response.code == 429:
                raise ValueError('小红书访问过于频繁（429），请稍后重试')
            break
        finally:
            response.close()
    raise ValueError('小红书分享链接未返回具体笔记，请重新复制完整链接，或在小红书网页窗口正常打开')


def browser_info(media, source_url):
    page = str(media.get('page_url', ''))
    actual, expected = note_id(page), note_id(source_url)
    if not actual or not expected or actual != expected:
        raise ValueError('网页笔记与原任务不一致，请重新打开原笔记')
    if media.get('encrypted'):
        raise ValueError('当前视频使用受保护的播放器')
    ua = str(media.get('user_agent', ''))
    if len(ua) > 1000 or any(c in ua for c in '\r\n'):
        raise ValueError('无效浏览器信息')
    resources = media.get('resources') or [{'url': media.get('url', '')}]
    if not isinstance(resources, list) or len(resources) > 60:
        raise ValueError('网页视频资源格式无效')
    formats, seen = [], set()
    for resource in resources:
        url = str(resource.get('url', ''))
        safe_url(url, ('xhscdn.com', 'xiaohongshu.com'))
        if url in seen:
            continue
        seen.add(url)
        fmt = dict(format_id=f'web-{len(formats)}', url=url, ext='mp4',
                   http_headers={'Referer': page, 'User-Agent': ua})
        for key in ('width', 'height'):
            value = int(resource.get(key) or 0)
            if 0 < value < 20000:
                fmt[key] = value
        if urlsplit(url).path.lower().endswith('.m3u8'):
            fmt['protocol'] = 'm3u8_native'
        formats.append(fmt)
    if not formats:
        raise ValueError('网页没有提供可下载视频')
    duration = float(media.get('duration') or 0)
    return dict(id=actual, title=str(media.get('title') or actual)[:500],
                uploader=str(media.get('author') or '网页未提供作者')[:200],
                duration=duration if 0 < duration < 21600 else None,
                webpage_url=page, extractor_key='XiaohongshuBrowser', formats=formats,
                thumbnail=media.get('thumbnail') if str(media.get('thumbnail') or '').startswith('https://') else None)
