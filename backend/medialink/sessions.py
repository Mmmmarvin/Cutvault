"""User-selected Netscape cookies, kept in memory; never inspect browser profiles."""
from http.cookiejar import Cookie, CookieJar
import time
import re
from .platforms import GROUPS, host_matches


def parse_netscape(text, platform):
    if platform not in GROUPS or len(text.encode()) > 2_000_000:raise ValueError('会话文件不支持或过大')
    cookies=[]
    for line in text.splitlines():
        if line.startswith('#HttpOnly_'):line=line[len('#HttpOnly_'):]
        elif line.startswith('#') or not line.strip():continue
        fields=line.split('\t')
        if len(fields)!=7:raise ValueError('请使用 Netscape cookies.txt 格式文件，不接受 JSON 或浏览器数据库')
        domain,subdomain,path,secure,expires,name,value=fields
        if not host_matches(domain,GROUPS[platform]):continue
        if not expires.isdigit() or subdomain not in ('TRUE','FALSE') or secure not in ('TRUE','FALSE'):raise ValueError('Cookie 文件格式无效')
        if int(expires) and int(expires)<=time.time():continue
        cookies.append(dict(domain=domain,path=path,name=name,value=value,expires=int(expires) or None))
    cookie_jar(cookies,platform)
    if not cookies:raise ValueError('文件中没有该平台未过期的会话，请重新导出该平台的 cookies.txt')
    return cookies


def cookie_jar(cookies, platform):
    if platform not in GROUPS or len(cookies)>200:raise ValueError('会话平台或数量无效')
    jar=CookieJar()
    for c in cookies:
        domain,name,value,path=c.get('domain',''),c.get('name',''),c.get('value',''),c.get('path','/')
        if not all(isinstance(x,str) for x in (domain,name,value,path)):raise ValueError('会话格式无效')
        if not host_matches(domain,GROUPS[platform]) or not name or len(name)>256 or len(value)>16000 or any(x in name+value+path for x in '\r\n\x00') or not path.startswith('/'):raise ValueError('会话域或字段无效')
        jar.set_cookie(Cookie(0,name,value,None,False,domain,domain.startswith('.'),domain.startswith('.'),path,True,True,c.get('expires'),c.get('expires') is None,None,None,{},False))
    return jar


def redact(text, cookies=()):
    text=str(text)
    for c in cookies:
        if len(c.get('value',''))>=4:text=text.replace(c['value'],'[会话已隐藏]')
    return re.sub(r'(https?://[^\s?]+)\?[^\s]+',r'\1?[参数已隐藏]',text)[-2000:]


def failure(error, platform):
    text=str(error).lower()
    if platform == '小红书' and '429' not in text and 'too many requests' not in text:
        return 'xiaohongshu_session', '已识别小红书链接，暂未取得视频。请点击“打开小红书并验证”，正常打开原笔记并播放视频后，点击“使用当前视频并重试”。登录、失效链接或图文笔记也可能导致解析失败。', 0
    if platform=='YouTube' and any(x in text for x in ("not a bot",'sign in to confirm','login required','authentication')):
        return 'youtube_session','YouTube 要求验证身份。先在自己的浏览器打开视频并正常登录/验证，再选择“导入 YouTube 会话并重试”。浏览器登录不会自动同步到本应用。',300
    if '429' in text or 'too many requests' in text:
        return 'rate_limited','平台暂时限流，已暂停该平台请求 5 分钟。请稍后重试，避免连续点击。',300
    if platform=='YouTube' and any(x in text for x in ('po token','requested format is not available','sabr')):
        return 'youtube_format','YouTube 未提供可用的下载格式，可能需要有效会话或解析器适配。本版不会伪造令牌或绕过验证。',0
    if platform in ('X','Facebook') and any(x in text for x in ('login','log in','sign in','403','guest token')):
        return 'platform_session',f'{platform} 当前资源需要有效会话或受访问限制。可导入本人在该平台的会话后重试；私密、付费或无权限视频不会自动解锁。',60
    if platform in ('淘宝/天猫','京东','亚马逊'):
        return 'product_browser','暂未直接取得商品视频。请打开商品页面，正常播放目标视频后点击“使用当前视频并重试”。仅支持页面已提供的可访问资源。',0
    return '',redact(error),0
