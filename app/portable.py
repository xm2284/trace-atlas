"""A self-contained, offline-readable report built exclusively from persisted evidence."""
from datetime import datetime, timezone, timedelta
from html import escape
from urllib.parse import urlsplit
import footprints

def h(s):
    return escape(str(s or ""),quote=True)

def link(url,label=None):
    if not footprints.db.web_url(url):
        return ""
    return f'<a href="{h(url)}" target="_blank" rel="noopener noreferrer">{h(label or url)} ↗</a>'

def references(ids):
    return " ".join(f'<a class="ref" href="#e{i}">E{i}</a>' for i in ids)

STYLE="""
*{box-sizing:border-box}html{scroll-behavior:smooth}body{background:#f5f4ee;color:#253329;margin:0;font:15px/1.7 system-ui,"Microsoft YaHei",sans-serif}
main,header,footer{width:min(1140px,92%);margin:auto}header{display:flex;align-items:center;justify-content:space-between;padding:16px 0;border-bottom:1px solid #cbd0c2;color:#485949}
header b{letter-spacing:.05em}header span,small{font-size:12px;color:#596657}h1,h2,p{margin:0}h1{font:700 clamp(36px,6vw,78px)/1.12 "SimSun",serif;margin:28px 0 9px;letter-spacing:-.07em}h1 i{color:#c56b42}h2{font-size:23px;color:#314639}
a{color:#345f4b;text-decoration:underline;text-underline-offset:3px;overflow-wrap:anywhere}nav{display:flex;gap:14px;flex-wrap:wrap;padding:12px 0;margin-top:8px;border-top:1px solid #ced4c6}
section{margin:20px 0;background:#fffef8;border:1px solid #d4d9cb;border-radius:12px;padding:clamp(14px,2.3vw,28px);scroll-margin-top:12px}
.totals{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;border-block:1px solid #d0d6c8;margin:18px 0}.totals div{padding:8px 0}.totals b{display:block;font:36px Georgia,serif;color:#243e31}
.dark{background:#1d2d24;color:#e6ecdf;border-color:#334b39}.dark h2,.dark summary{color:#e6ecdf}.dark small{color:#b7c8b3}.dark a{color:#bfdec3}.tree{border-left:1px solid #667d69;margin:10px 0 0 9px;padding:0 0 0 17px}
summary{cursor:pointer;font-weight:600;padding:4px 0}details{margin:6px 0}.ref{display:inline-block;color:#355341;background:#e6eddf;border-radius:4px;font:11px/1.7 monospace;padding:0 5px;margin:2px;text-decoration:none}
article{padding:11px 0;border-top:1px solid #e0e4d7;overflow-wrap:anywhere;scroll-margin:14px}article strong{display:block}article:target{background:#f5e8cb}article p,li{font-size:14px}
table{border-collapse:collapse}td,th{padding:5px 12px 5px 0;border-bottom:1px solid #e1e4d8;text-align:left}footer{padding:10px 0 30px;font-size:12px;color:#61705e}.intro{color:#52604e}.topic{display:flex;align-items:baseline;flex-wrap:wrap;gap:6px;padding:7px 0}
@media(max-width:590px){.totals{grid-template-columns:repeat(2,1fr)}.totals b{font-size:26px}header span{display:none}}
@media print{body,section,.dark{background:white;color:black}.dark h2,.dark summary,.dark small{color:black}nav{display:none}section{border:0;padding:0}article{break-inside:avoid}}
"""
def html(r,info):
    c=r["counts"]
    timestamp=datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")
    ended=all(t["state"] not in footprints.db.ACTIVE for t in info["tasks"])
    out=['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
         '<meta http-equiv="Content-Security-Policy" content="default-src &#39;none&#39;; style-src &#39;unsafe-inline&#39;; base-uri &#39;none&#39;">',
         "<title>迹查 · "+h(r["input"])+" 的个人公开足迹</title><style>"+STYLE+"</style>",
         '<header><b>迹查　Trace Atlas</b><span>个人公开足迹 · 本机存档</span></header><main><h1>足迹档案<i>.</i></h1>',
         f'<p class="intro">{h(" / ".join(r["aliases"]))}　·　{timestamp}（北京时间）　·　{"任务已结束" if ended else "运行中快照"}</p>',
         '<div class="totals">']
    for title,value in (("本人确认主页",c["owned"]),("作品关联主页",c.get("linked",0)),("公开视频",c.get("video",0)),("命中候选",c["candidates"])):
        out.append(f"<div><b>{value:,}</b>{title}</div>")
    out.append('</div><nav><a href="#summary">画像摘要</a><a href="#private">注册线索</a><a href="#map">关系与思维导图</a><a href="#timeline">时间线与证据</a><a href="#accounts">账号复核</a><a href="#coverage">覆盖明细</a></nav>')
    out.append('<section id="summary"><h2>跨站作品与画像</h2>')
    for a in r["accounts"]:
        if not a.get("attribution") or a["state"] not in ("owned","linked"):
            continue
        out.append("<article><strong>"+link(a["url"],urlsplit(a["url"]).hostname)+"</strong>")
        for item in a["attribution"]:
            out.append("<p>"+h(item["detail"])+"　"+link(item["source"],"作者原文")+"</p>")
        source=next((s["message"] for s in r["sources"] if s["owner"]==a["url"]),"")
        out.append("<p>"+h(source)+"</p></article>")
    out.append('<p>作品主题来自项目介绍、标签和可核对作者的公开视频标题。</p>')
    for name,refs in r["topics"].items():
        out.append(f'<div class="topic"><b>{h(name)}</b><small>{len(refs)} 份作品证据</small>{references(refs)}</div>')
    out.append("<p>"+("本人公开自述的学校见证据编号 "+references([f["id"] for f in r["evidence"] if f["kind"]=="school"]) if c.get("school") else "学校信息尚无本人明确自述。")+"</p>")
    if r["ai"]:
        out.append("<h3>AI 作品回顾</h3><small>"+h(r["ai"]["model"])+"</small>")
        for row in r["ai"]["insights"]:
            out.append("<p>"+h(row["text"])+" "+references(row["evidence"])+"</p>")
    out.append('</section><section id="private"><h2>联系方式与注册凭据</h2>')
    private=r.get("private",{})
    for contact in private.get("contacts",[]):
        origin="按 QQ 号生成，绑定待核" if contact["origin"]=="derived" else "本人提供"
        out.append(f'<article id="contact{contact["id"]}"><strong>{h(contact["label"])}　{h(contact["masked"])}</strong><small>{origin}</small>')
        for check in contact["checks"]:
            out.append("<p>"+h(check["detail"])+"　"+link(check["source"],"核对来源")+"</p>")
        out.append("</article>")
    for row in private.get("registrations",[]):
        category=footprints.personal.RECEIPTS.get(row["category"],"注册凭据")
        out.append("<article><small>"+h(category)+"</small><strong>"+h(row["service"])+"</strong><p>"+h(row["occurred"]+" · "+row["recipient"]+" · "+row["detail"])+"</p></article>")
    if not private.get("registrations"):
        out.append("<p>目前没有导入注册邮件或官方回执。</p>")
    out.append('</section><section id="map" class="dark"><h2>关系与思维导图</h2><small>展开分支查看所属主页、公开作品、个人线索或同名候选。</small><div class="tree">')
    if private.get("contacts"):
        out.append("<details><summary>个人注册线索</summary><ul>")
        for contact in private["contacts"]:
            out.append(f'<li><a href="#contact{contact["id"]}">{h(contact["label"])} · {h(contact["masked"])}</a>')
            receipts=[row for row in private.get("registrations",[]) if row["contact"]==contact["id"]]
            if receipts:
                out.append("<ul>")
                for row in receipts:
                    out.append("<li>"+h(row["service"]+" · "+row["occurred"]+" · "+row["detail"])+"</li>")
                out.append("</ul>")
            out.append("</li>")
        out.append("</ul></details>")
    for owner in [a for a in r["accounts"] if a["state"] in ("owned","linked")]:
        label="本人确认" if owner["state"]=="owned" else "作品关联"
        out.append("<details open><summary>"+label+"　"+h(urlsplit(owner["url"]).netloc)+"</summary><div class='tree'>")
        for kind,name in footprints.KINDS.items():
            rows=[f for f in r["evidence"] if f["owner"]==owner["url"] and f["kind"]==kind]
            if rows:
                out.append(f"<details><summary>{name}　{len(rows)}</summary><ul>")
                out.extend(f'<li><a href="#e{f["id"]}">{h(f["title"])}</a></li>' for f in rows)
                out.append("</ul></details>")
        out.append("</div></details>")
    for alias in r["aliases"]:
        cand=[a for a in r["accounts"] if a["state"]=="candidate" and alias in a["aliases"] and (a["found"] or (a["check"] or {}).get("status")=="exists")]
        out.append(f"<details><summary>网名 {h(alias)}　·　{len(cand)} 个待核候选</summary><ul>")
        out.extend("<li>"+link(a["url"])+"</li>" for a in cand)
        out.append("</ul></details>")
    if r["correlations"]:
        out.append("<details><summary>跨账号的候选关联</summary><ul>")
        for group in r["correlations"]:
            out.append("<li>"+h(" / ".join(group["reasons"]))+"　"+" · ".join(link(m["url"],m["site"]) for m in group["members"])+"</li>")
        out.append("</ul></details>")
    out.append('</div></section><section id="timeline"><h2>时间线与证据</h2>')
    for f in r["evidence"]:
        out.append(f'<article id="e{f["id"]}"><small>E{f["id"]}　{h(f["occurred"][:10] or "日期未提供")}　{footprints.KINDS[f["kind"]]}</small><strong>{h(f["title"])}</strong><p>{h(f["summary"])}</p>{link(f["url"],"公开网页")}　{link(f["source"],"原始来源")}</article>')
    out.append('</section><section id="accounts"><h2>账号复核</h2>')
    for state,label in (("linked","作品关联"),("owned","本人确认"),("strong","命中候选"),("weak","弱信号"),("wall","访客验证页"),("excluded","已排除")):
        group=[]
        for a in r["accounts"]:
            category=a["state"]
            if category=="candidate":
                category="strong" if a["found"] or (a["check"] or {}).get("status")=="exists" else "weak"
            if category==state:
                group.append(a)
        if group:
            out.append(f"<details><summary>{label}　{len(group)}</summary><ul>")
            for a in group:
                detail=(a["check"] or {}).get("detail") or a["review"] or "待本人复核"
                ids="，".join("#"+str(i) for i in a["ids"])
                out.append("<li>"+link(a["url"])+"　"+h(detail)+" <small>"+h(ids)+"</small></li>")
            out.append("</ul></details>")
    out.append('</section><section id="coverage"><h2>覆盖明细</h2><table><thead><tr><th>工具</th><th>网名</th><th>判定</th><th>回执</th></tr></thead><tbody>')
    tags={"found":"命中","maybe":"可能","miss":"未匹配","skip":"跳过","error":"异常"}
    for g in r["coverage"]:
        out.append(f"<tr><td>{h(g['engine'])}</td><td>{h(g['handle'])}</td><td>{tags[g['status']]}</td><td>{g['count']:,}</td></tr>")
    out.append("</tbody></table>")
    for s in r["sources"]:
        out.append("<p><small>"+h(s["message"])+"</small></p>")
    out.append("</section></main><footer>个人公开足迹自查。仅打开来源链接时会访问外部平台。报告不包含网关密钥。</footer></html>")
    return "".join(out)

