"""Public redirect resolution and explicit, in-memory Douyin sessions."""
from http.cookiejar import Cookie, CookieJar
import re
from urllib.parse import urlsplit, urljoin
from urllib.request import build_opener, HTTPRedirectHandler, HTTPCookieProcessor, Request
from urllib.error import HTTPError


def allowed_host(host):
    host = (host or '').lstrip('.').lower()
    return any(host == d or host.endswith('.' + d) for d in ('douyin.com', 'iesdouyin.com'))


def checked_url(url):
    p = urlsplit(url)
    if p.scheme != 'https' or not allowed_host(p.hostname) or p.username or p.password or p.port not in (None, 443):
        raise ValueError('抖音分享链接跳转到了非抖音 HTTPS 地址，已停止。')
    return url


def cookie_jar(cookies):
    jar = CookieJar()
    if len(cookies) > 200:
        raise ValueError('会话条目过多')
    for c in cookies:
        domain = c.get('domain', '')
        if not allowed_host(domain):
            raise ValueError('仅接受抖音会话')
        name, value = c.get('name', ''), c.get('value', '')
        if not name or len(name) > 256 or len(value) > 16000 or any(x in name + value for x in '\r\n\x00'):
            raise ValueError('无效会话条目')
        path = c.get('path', '/')
        if not isinstance(path, str) or not path.startswith('/'):
            raise ValueError('无效会话路径')
        jar.set_cookie(Cookie(0, name, value, None, False, domain, domain.startswith('.'),
                              domain.startswith('.'), path, True, True, None, True,
                              None, None, {}, False))
    return jar


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def resolve(url, cookies=(), opener=None):
    checked_url(url)
    # Details links do not need a redundant web page request.
    match = re.fullmatch(r'/video/(\d+)/?', urlsplit(url).path)
    if match and urlsplit(url).hostname in ('www.douyin.com', 'douyin.com'):
        return 'https://www.douyin.com/video/' + match.group(1)
    if urlsplit(url).hostname not in ('v.douyin.com', 'www.iesdouyin.com', 'iesdouyin.com'):
        return url
    op = opener or build_opener(NoRedirect(), HTTPCookieProcessor(cookie_jar(cookies)))
    seen = set()
    for _ in range(6):
        checked_url(url)
        if url in seen:
            raise ValueError('分享链接出现循环跳转，请重新复制视频链接。')
        seen.add(url)
        try:
            response = op.open(Request(url), timeout=15)
        except HTTPError as e:
            response = e
        try:
            status = response.code
            location = response.headers.get('Location')
            if status in (301, 302, 303, 307, 308) and location:
                url = checked_url(urljoin(url, location))
                match = re.fullmatch(r'/video/(\d+)/?', urlsplit(url).path)
                if match and urlsplit(url).hostname in ('www.douyin.com', 'douyin.com'):
                    return 'https://www.douyin.com/video/' + match.group(1)
                continue
            if status in (401, 403, 429):
                raise ValueError('抖音限制了分享链接访问，请在抖音验证窗口完成验证后重试。')
            break
        finally:
            response.close()
    raise ValueError('短链接未返回具体视频（可能跳转首页、已失效或需要验证）。请在抖音验证窗口打开原链接，或重新复制；不会猜测或替换成其他视频。')


def friendly_error(error, is_douyin):
    text = str(error)
    if is_douyin and any(x in text.lower() for x in ('fresh cookies', '403', 'forbidden', '需要验证', '完成验证', '未返回具体视频')):
        return 'douyin_session', ('已识别抖音链接，但尚未取得视频资源。请点击“打开抖音并验证”，在新窗口正常打开视频后，点击“使用当前视频并重试”。验证后仍失败时，可能是平台接口变化；不会自动绕过验证。')
    return '', text[-4000:]


def browser_info(media, source_url):
    """Validate a resource offered by the visible, normally loaded video element."""
    page = media.get('page_url', '')
    checked_url(page)
    actual = re.fullmatch(r'/video/(\d+)/?', urlsplit(page).path)
    expected = re.fullmatch(r'/video/(\d+)/?', urlsplit(source_url).path)
    if not actual or (expected and actual.group(1) != expected.group(1)):
        raise ValueError('验证窗口的视频与原任务不一致，请重新打开原视频。')
    resource = media.get('url', '')
    p = urlsplit(resource)
    if p.scheme != 'https' or p.username or p.password or p.port not in (None, 443) or not any((p.hostname or '') == d or (p.hostname or '').endswith('.' + d) for d in ('douyinvod.com', 'douyin.com', 'bytecdn.cn', 'snssdk.com')):
        raise ValueError('网页尚未提供支持的直接视频资源；请等待视频正常播放。不支持 blob 或加密媒体。')
    height, width = int(media.get('height') or 0), int(media.get('width') or 0)
    duration = float(media.get('duration') or 0)
    if not (0 < height < 20000 and 0 < width < 20000 and 0 < duration < 21600):
        raise ValueError('视频信息尚未载入，请播放后重试。')
    ua = str(media.get('user_agent', ''))
    if len(ua) > 1000 or '\n' in ua or '\r' in ua:
        raise ValueError('无效浏览器信息')
    return dict(id=actual.group(1), title=str(media.get('title') or actual.group(1))[:500],
                uploader=str(media.get('author') or '网页未提供作者')[:200], duration=duration,
                webpage_url='https://www.douyin.com/video/' + actual.group(1), extractor_key='DouyinBrowser',
                thumbnail=media.get('thumbnail') if str(media.get('thumbnail') or '').startswith('https://') else None,
                formats=[dict(format_id='browser-playback', url=resource, ext='mp4', format_note='网页可用资源',
                              http_headers={'Referer': 'https://www.douyin.com/', 'User-Agent': ua})])
