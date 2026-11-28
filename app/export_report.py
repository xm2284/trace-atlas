"""Portable report and graph exports reuse precisely the evidence shown in the dashboard."""
from urllib.parse import urlsplit
import footprints

def graph(r):
    nodes=[]
    edges=[]
    def add(key,label,kind,source=""):
        nodes.append({"id":key,"label":label,"kind":kind,"source":source})
    def edge(source,target,kind):
        edges.append({"source":source,"target":target,"kind":kind})
    add("root","本人自查","root")
    for i,alias in enumerate(r["aliases"]):
        add(f"alias:{i}",alias,"alias")
        edge("root",f"alias:{i}","提供网名")
    owners={}
    for i,a in enumerate(r["accounts"]):
        key=f"account:{i}"
        owners[a["url"]]=key
        add(key,a["url"],a["state"],a["url"])
        if a["state"]=="owned":
            edge("root",key,"本人确认")
        for alias in a["aliases"]:
            if alias in r["aliases"]:
                edge(f"alias:{r['aliases'].index(alias)}",key,"同名站点回执")
    documents={}
    def document(url):
        if url not in documents:
            key=f"document:{len(documents)}"
            documents[url]=key
            add(key,urlsplit(url).hostname+urlsplit(url).path,"document",url)
        return documents[url]
    for a in r["accounts"]:
        for row in a.get("attribution",[]):
            source=document(row["source"])
            edge(owners.get(row["anchor"],"root"),source,"本人作品")
            edge(source,owners[a["url"]],row["detail"] if a["state"]!="excluded" else "已排除的候选链接")
    private=r.get("private",{})
    for c in private.get("contacts",[]):
        key=f"contact:{c['id']}"
        add(key,c["label"]+" · "+c["masked"],"contact")
        edge("root",key,"按 QQ 号生成，绑定待核" if c["origin"]=="derived" else "本人提供")
        for chk in c["checks"]:
            if chk["source"]:
                edge(key,document(chk["source"]),chk["detail"])
    for row in private.get("registrations",[]):
        key=f"receipt:{row['contact']}:{row['fingerprint']}"
        add(key,row["service"]+" · "+row["occurred"],"receipt")
        edge(f"contact:{row['contact']}",key,row["detail"])
    for f in r["evidence"]:
        add(f"E{f['id']}",f["title"],f["kind"],f["url"])
        edge(owners.get(f["owner"],"root"),f"E{f['id']}",footprints.KINDS[f["kind"]])
    for i,(name,refs) in enumerate(r["topics"].items()):
        add(f"topic:{i}",name,"topic")
        for ev in refs:
            edge(f"E{ev}",f"topic:{i}","标题、介绍或标签含相关词")
    for lead in r["leads"]:
        key=f"log:{lead['id']}"
        add(key,lead["raw"] or lead["site"],"lead",lead["url"])
        origin=owners.get(lead["origin"])
        if origin:
            edge(origin,key,"主页披露的关联线索")
        elif lead["handle"] in r["aliases"]:
            edge(f"alias:{r['aliases'].index(lead['handle'])}",key,"工具提取的待核线索")
    for index,group in enumerate(r["correlations"]):
        key=f"cluster:{index}"
        add(key," / ".join(group["reasons"]),"candidate_group")
        for member in group["members"]:
            origin=owners.get(footprints.canonical(member["url"]))
            if origin:
                edge(origin,key,"公开信号相似，待本人复核")
    return {"job":r["id"],"nodes":nodes,"edges":edges}

def mtext(value):
    return str(value or "").replace("\\","\\\\").replace("|","\\|").replace("\n"," ").replace("[","\\[").replace("]","\\]").replace("<","&lt;").replace(">","&gt;")

def mdlink(url):
    return "<"+url.replace("<","%3C").replace(">","%3E").replace(" ","%20")+">"

def markdown(r):
    c=r["counts"]
    lines=["# 个人公开足迹报告","",f"任务 `{r['id']}` · 网名 "+ "、".join(mtext(s) for s in r["aliases"]),"",
           f"本人确认 {c['owned']} 个主页，作品关联 {c.get('linked',0)} 个主页，{c['candidates']} 个候选，{c['weak']} 个弱信号，{c['wall']} 个访客验证页。","",
           "## 公开作品与资料","",f"公开项目记录 {c.get('project',0)} 份（含跨站镜像），派生仓库 {c.get('fork',0)} 份，公开投稿 {c.get('video',0)} 条，有来源的公开发言 {c.get('post',0)} 条。",
           "学校自述见下方带来源记录。" if c.get("school") else "学校未提供有来源的本人自述。","","## 作品主题",""]
    for topic,refs in r["topics"].items():
        lines.append("- "+topic+" · "+", ".join("E"+str(i) for i in refs))
    if r["ai"]:
        lines.extend(["","## AI 摘要","",f"模型 {mtext(r['ai']['model'])}",""])
        for row in r["ai"]["insights"]:
            lines.append("- "+mtext(row["text"])+" · "+", ".join("E"+str(i) for i in row["evidence"]))
    lines+=["","## 时间线和来源",""]
    for f in r["evidence"]:
        lines.append(f"- **E{f['id']}** · {mtext(f['occurred'][:10] or '日期未提供')} · {footprints.KINDS[f['kind']]} · {mtext(f['title'])}。{mtext(f['summary'])} {mdlink(f['url'])} · 来源 {mdlink(f['source'])}")
    lines+=["","## 账号复核",""]
    for a in r["accounts"]:
        state={"owned":"本人确认","linked":"作品关联","excluded":"已排除","wall":"访客验证页","candidate":"候选"}[a["state"]]
        check=a["check"]["detail"] if a["check"] else "尚无独立的平台复核"
        lines.append(f"- {state} · {mdlink(a['url'])} · {mtext(check)} · 引擎回执 "+", ".join("#"+str(i) for i in a["ids"]))
        for src in a.get("attribution",[]):
            lines.append("  - "+mtext(src["detail"])+" · "+mdlink(src["source"]))
    private=r.get("private",{})
    if private.get("contacts"):
        lines+=["","## 联系方式与注册凭据",""]
        for c in private["contacts"]:
            lines.append("- "+c["label"]+" "+mtext(c["masked"])+" · "+("按 QQ 号生成，绑定待核" if c["origin"]=="derived" else "本人提供"))
            for chk in c["checks"]:
                lines.append("  - "+mtext(chk["detail"])+(" "+mdlink(chk["source"]) if chk["source"] else ""))
        for row in private.get("registrations",[]):
            lines.append("- "+mtext(footprints.personal.RECEIPTS.get(row["category"],"注册凭据")+" · "+row["occurred"]+" · "+row["service"]+" · "+row["recipient"]+" · "+row["detail"]))
    if r["leads"]:
        lines+=["","## 可继续复核的线索",""]
        for lead in r["leads"]:
            lines.append(f"- 日志 #{lead['id']} · {mtext(lead['reason'])} · {mtext(lead['raw'])} {mdlink(lead['url']) if lead['url'] else ''} · 提取来源 {mdlink(lead['origin']) if lead['origin'] else '工具比对记录'}")
    if r["correlations"]:
        lines+=["","## 跨账号的候选关联",""]
        for group in r["correlations"]:
            lines.append("- "+" / ".join(mtext(s) for s in group["reasons"])+" · "+"、".join(mdlink(m["url"]) for m in group["members"]))
    lines+=["","## 查询覆盖","","| 工具 | 网名 | 判定 | 回执数 |","| --- | --- | --- | ---: |"]
    for g in r["coverage"]:
        lines.append(f"| {g['engine']} | {mtext(g['handle'])} | {g['status']} | {g['count']} |")
    lines+=["","公开页面只能提供可见足迹。查询错误、访客验证、无匹配和从未注册是不同情形。",""]
    return "\n".join(lines)

