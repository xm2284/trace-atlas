"""Match public profile directories by their actual host, including Chinese platform aliases."""
import re
from urllib.parse import urlsplit

PLATFORMS = {
    "知乎": ("zhihu.com",), "微博": ("weibo.com", "weibo.cn"),
    "哔哩哔哩": ("bilibili.com",), "豆瓣": ("douban.com",), "小红书": ("xiaohongshu.com",),
    "抖音": ("douyin.com",), "快手": ("kuaishou.com",), "百度": ("baidu.com",),
    "掘金": ("juejin.cn", "juejin.im"), "简书": ("jianshu.com",), "语雀": ("yuque.com",),
    "博客园": ("cnblogs.com",), "思否": ("segmentfault.com",), "开源中国": ("oschina.net",),
    "码云": ("gitee.com",), "力扣": ("leetcode.cn", "leetcode-cn.com"), "牛客": ("nowcoder.com",),
    "洛谷": ("luogu.com.cn",), "酷安": ("coolapk.com",), "即刻": ("okjike.com",),
    "少数派": ("sspai.com",), "机核": ("gcores.com",), "知识星球": ("zsxq.com",),
    "网易": ("163.com", "lofter.com"), "腾讯": ("qq.com",), "阿里云": ("aliyun.com",),
    "微信": ("weixin.qq.com",), "竹白": ("zhubai.love",), "站酷": ("zcool.com.cn",),
    "萌娘百科": ("moegirl.org.cn",), "Bangumi": ("bgm.tv","bangumi.tv","chii.in"),
    "CSDN": ("csdn.net",), "V2EX": ("v2ex.com",), "Linux.do": ("linux.do",),
    "AcFun": ("acfun.cn",), "51CTO": ("51cto.com",), "HelloGitHub": ("hellogithub.com",),
    "爱发电": ("afdian.com","afdian.net"), "稀土": ("xitu.io",),
    "巴哈姆特": ("gamer.com.tw",), "香港高登": ("hkgolden.com",), "Dcard": ("dcard.tw",),
}
COMMON_HOSTS = set("github.com gitlab.com codeberg.org pypi.org npmjs.com keybase.io reddit.com ycombinator.com dev.to steampowered.com steamcommunity.com soundcloud.com twitch.tv wattpad.com medium.com behance.net bandcamp.com".split())
CN_HOSTS = {host for hosts in PLATFORMS.values() for host in hosts}

def host_of(url):
    try:
        return (urlsplit(str(url)).hostname or "").lower().rstrip(".")
    except ValueError:
        return ""

def site_host(item):
    if isinstance(item, str):
        url=item
    elif isinstance(item, dict):
        url=item.get("urlMain") or item.get("url")
    else:
        url=getattr(item,"url_main","") or getattr(item,"url","")
    return host_of(url)

def matches_host(host, domains):
    return any(host==domain or host.endswith("."+domain) for domain in domains)

def select_sites(catalog,scope,site=""):
    if scope=="all":
        # Prioritize regional services so useful results arrive during a long run.
        local,rest=[],[]
        for key,item in catalog.items():
            host=site_host(item)
            (local if host.endswith((".cn",".tw",".hk")) or matches_host(host,CN_HOSTS) else rest).append(key)
        return local+rest
    target=site.strip().casefold()
    named=next((hosts for name,hosts in PLATFORMS.items() if name.casefold()==target),())
    domain=host_of(site) if "://" in site else target
    if scope=="site" and not named and domain:
        domain=domain.removeprefix("www.")
        # Resolve a catalog name to its actual host to include equivalent subdomains.
        named={domain} if "." in domain else {site_host(v).removeprefix("www.") for k,v in catalog.items()
                if k.casefold().split(":")[-1]==target and site_host(v)}
    names=[]
    for key,item in catalog.items():
        host=site_host(item)
        regional=matches_host(host,CN_HOSTS)
        if scope=="china":
            keep=regional or host.endswith((".cn",".hk",".tw"))
        elif scope=="common":
            keep=regional or matches_host(host,COMMON_HOSTS)
        else:
            keep=key.casefold()==target or matches_host(host,named)
        if keep:
            names.append(key)
    return names
