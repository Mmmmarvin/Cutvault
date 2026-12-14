"""Extract public platform links without accepting arbitrary download URLs."""
import re
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

PLATFORMS = {
    'douyin.com': '抖音', 'iesdouyin.com': '抖音',
    'xiaohongshu.com': '小红书', 'xhslink.com': '小红书', 'xhslink.cn': '小红书',
    'instagram.com': 'Instagram', 'tiktok.com': 'TikTok',
    'youtube.com': 'YouTube', 'youtu.be': 'YouTube',
    'bilibili.com': 'Bilibili', 'b23.tv': 'Bilibili',
}
from .platforms import GROUPS
for label, domains in GROUPS.items():
    PLATFORMS.update({domain: label for domain in domains})

TRACKING = {'utm_source', 'utm_medium', 'utm_campaign', 'utm_content', 'utm_term', 'fbclid'}


def normalize(raw):
    p = urlsplit(raw.strip())
    host = (p.hostname or '').lower()
    xhs_http = p.scheme == 'http' and any(host == d or host.endswith('.' + d) for d in GROUPS['小红书'])
    if (p.scheme != 'https' and not xhs_http) or p.username or p.password or p.port not in (None, 443):
        raise ValueError('仅接受受支持平台的 HTTPS 链接')
    platform = next((v for k, v in PLATFORMS.items() if host == k or host.endswith('.' + k)), None)
    if not platform:
        raise ValueError('链接不属于受支持的平台')
    query = urlencode([(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if k not in TRACKING])
    return urlunsplit(('https', host, p.path or '/', query, '')), platform


def missing_link_message(text):
    if '抖音' in text or '复制打开' in text:
        return ('识别到抖音分享文案，但其中没有视频网址。末尾口令不能直接用于下载。\n'
                '请在抖音打开该视频 → 分享 → 复制链接，再完整粘贴；内容应包含 v.douyin.com/… 或 douyin.com/video/…。\n'
                '如果只复制到口令，请在浏览器打开该视频后复制地址栏网址。')
    return '未找到支持的视频网址。请粘贴视频链接或包含链接的完整分享文案。'


def extract(text):
    # Invisible clipboard formatting must not split a valid URL.
    text = re.sub(r'[\u200b\u200c\u200d\ufeff]', '', text)
    domains = '|'.join(re.escape(d) for d in PLATFORMS)
    end = r'[^\s<>"\u3000\u4e00-\u9fff，。；！）】》、]*'
    pattern = r'https?://' + end + r'|(?<![\w./@:-])(?:[a-z0-9-]+\.)*(?:' + domains + r')(?=/|[?#]|\s|$)' + end
    found, errors, seen = [], [], set()
    for match in re.finditer(pattern, text, re.IGNORECASE):
        raw = match.group(0).rstrip('.,;!?，。；！）】》、)]}')
        if not re.match(r'https?://', raw, re.IGNORECASE):
            raw = 'https://' + raw
        try:
            url, platform = normalize(raw)
            if url not in seen:
                found.append({'url': url, 'platform': platform})
                seen.add(url)
        except ValueError as e:
            errors.append({'url': raw, 'error': str(e)})
    return found, errors
