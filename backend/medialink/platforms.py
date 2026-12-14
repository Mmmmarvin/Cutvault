"""Explicit platform boundaries shared by extraction and local sessions."""
from urllib.parse import urlsplit, parse_qs
import re

GROUPS = {
    '小红书': ('xiaohongshu.com', 'xhslink.com', 'xhslink.cn'),
    'YouTube': ('youtube.com', 'youtu.be', 'youtube-nocookie.com'),
    'X': ('x.com', 'twitter.com', 't.co'),
    'Facebook': ('facebook.com', 'fb.watch', 'fb.com'),
    '淘宝/天猫': ('taobao.com', 'tmall.com', 'tb.cn'),
    '京东': ('jd.com', '3.cn', 'jd.hk'),
    '亚马逊': ('amazon.com', 'amazon.cn', 'amazon.co.jp', 'amazon.co.uk', 'amazon.de', 'amazon.fr', 'amazon.it', 'amazon.es', 'amazon.ca', 'amazon.com.au', 'amazon.in', 'amzn.to'),
    '微信视频号': ('weixin.qq.com', 'channels.weixin.qq.com', 'finder.video.qq.com'),
}
COMMERCE = {'淘宝/天猫', '京东', '亚马逊'}
MEDIA_DOMAINS = {
    '淘宝/天猫': ('alicdn.com', 'taobao.com', 'tmall.com', 'tbcdn.cn'),
    '京东': ('360buyimg.com', 'jd.com', 'jcloudcs.com', 'jdcloud.com'),
    '亚马逊': ('media-amazon.com', 'ssl-images-amazon.com', 'amazon.com', 'amazonaws.com'),
}


def host_matches(host, domains):
    return any((host or '').lower().lstrip('.') == d or (host or '').lower().lstrip('.').endswith('.' + d) for d in domains)


def platform_for(url):
    host = urlsplit(url).hostname
    return next((p for p, domains in GROUPS.items() if host_matches(host, domains)), None)


def safe_url(url, domains):
    p = urlsplit(url)
    if p.scheme != 'https' or p.username or p.password or p.port not in (None,443) or not host_matches(p.hostname, domains):
        raise ValueError('网址不属于当前平台允许的 HTTPS 域名')
    return p


def product_id(url, platform):
    p = urlsplit(url)
    if platform == '淘宝/天猫': return parse_qs(p.query).get('id', [''])[0]
    if platform == '京东':
        match = re.search(r'/(\d{5,})\.html', p.path)
    elif platform == '亚马逊':
        match = re.search(r'/(?:dp|gp/product)/([A-Z0-9]{10})(?:/|$)', p.path, re.I)
    else: return ''
    return match.group(1) if match else ''


def commerce_info(media, source_url):
    platform = platform_for(source_url)
    if platform not in COMMERCE: raise ValueError('仅限商品详情页')
    page = str(media.get('page_url', ''))
    safe_url(page, GROUPS[platform])
    actual, expected = product_id(page, platform), product_id(source_url, platform)
    if not actual or (expected and actual != expected): raise ValueError('当前商品与原任务不一致，或尚未进入商品详情页')
    resource = str(media.get('url',''))
    parsed = safe_url(resource, MEDIA_DOMAINS[platform])
    if not re.search(r'\.(?:mp4|m4v|m3u8)(?:$|/)',parsed.path,re.I): raise ValueError('当前仅支持网页直接提供的 MP4 或 HLS 商品视频')
    if media.get('encrypted'): raise ValueError('不支持受保护或加密视频')
    ua = str(media.get('user_agent',''))
    if len(ua)>1000 or any(c in ua for c in '\r\n'):raise ValueError('无效浏览器信息')
    fmt = dict(format_id='product-web',url=resource,ext='mp4',http_headers={'Referer':page,'User-Agent':ua})
    if '.m3u8' in parsed.path.lower(): fmt['protocol']='m3u8_native'
    return dict(id=actual,title=str(media.get('title') or actual)[:500],uploader=platform,
                webpage_url=page,extractor_key='ProductBrowser',formats=[fmt])
