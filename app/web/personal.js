"use strict";

const TrailUI = (() => {
  const {el, add, button, input, select, fields, safeLink, sheet, api, base, notice, wrap, dialog, num, dt} = Atlas;
  const origin = c => c.origin === "derived" ? "按 QQ 号生成 · 绑定待核" : "本人提供";
  const sourceName = url => { try { const u = new URL(url); return u.hostname + decodeURIComponent(u.pathname); } catch { return "公开来源"; } };
  const kindName = {registered:"注册成功邮件", activation:"激活邀请", official:"官方回执摘录"};
  function name(a) {
    const host = new URL(a.url).hostname;
    return ({"space.bilibili.com":"哔哩哔哩","gitee.com":"Gitee","gitlab.com":"GitLab","tieba.baidu.com":"百度贴吧","github.com":"GitHub"})[host] || host;
  }
  function summary(data, review, showFact, view) {
    const box = el("section","trail-discoveries");
    const owned = data.accounts.filter(a => a.attribution?.length && ["owned","linked"].includes(a.state));
    const exact = data.accounts.filter(a => a.state === "candidate" && a.check?.status === "exists");
    const numMatches = (data.private?.contacts || []).filter(c => c.checks.some(m => m.state === "matched")).length;
    box.append(add(el("div","trail-title"), add(el("div"),el("h3","","跨平台发现"),el("p","muted","作品作者栏、项目镜像和平台公开资料可以分别点开核对。")),button("查看注册线索",()=>view("contacts"),"text-btn")));
    const cards = el("div","trail-cards");
    for (const a of owned.sort((a,b) => (b.attribution[0].kind === "author") - (a.attribution[0].kind === "author"))) {
      const author = a.attribution.some(s => s.kind === "author");
      const items = data.evidence.filter(e => e.owner === a.url && (author ? e.kind === "video" : ["project","fork"].includes(e.kind)));
      const card = el("article","trail-card " + (author ? "creator" : "mirror"));
      card.append(add(el("div","trail-top"),el("span","trail-type",author ? "作者栏关联":"项目镜像关联"),el("small","mono",num(items.length)+(author?" 条投稿":" 个仓库"))));
      card.append(button(name(a)+" ↗",()=>review(a),"trail-platform"));
      const s = data.sources.find(s => s.owner === a.url);
      card.append(el("p","",s?.message || a.attribution[0].detail));
      const githubNames=new Set(data.evidence.filter(f=>f.owner.startsWith("https://github.com/")&&["project","fork"].includes(f.kind)).map(f=>f.title.toLowerCase()));
      const extras=author?[]:items.filter(f=>!githubNames.has(f.title.toLowerCase()));
      const examples=author?[items[0],items.at(-1)]:extras.length?extras.slice(0,3):items.slice(0,1);
      if(extras.length)card.append(el("small","muted","仅在本次 Gitee 目录看到的项目"));
      for(const work of [...new Set(examples)].filter(Boolean)){
        const caption=author?(work.occurred?.slice(0,10)||"")+" · "+work.title:work.title;
        card.append(button(caption,()=>showFact(work.id),"trail-work"));
      }
      card.append(safeLink(a.attribution[0].source,"查看作者原文 ↗"));
      cards.append(card);
    }
    const other = el("article","trail-card candidate-card");
    other.append(el("span","trail-type","官方接口核验"),el("h4","","待认领的公开账号"));
    if (!exact.length) other.append(el("p","","尚无需要认领的精确账号记录。"));
    for (const a of exact.slice(0,4)) other.append(button(name(a)+"  ·  "+(a.aliases[0] || "查看依据"),()=>review(a),"trail-work"));
    cards.append(other);
    box.append(cards);
    if (numMatches) box.append(button(num(numMatches)+" 类联系方式在已确认作品的作者联系区精确匹配　查看依据 →",()=>view("contacts"),"trail-match"));
    return box;
  }
  function contactForm() {
    const container = el("details","contact-inputs");
    container.append(el("summary","","手机号、QQ 和邮箱（可选）"));
    const values = {};
    for (const [key,title,ph] of [["phone","手机号","中国大陆手机号"],["qq","QQ 号","常用 QQ 号"],["email","邮箱","你实际使用的邮箱"]]) {
      const [label,field] = input(title,"input",{placeholder:ph,type:key === "email" ? "email" : "text",maxLength:key === "email" ? 254 : 22,autocomplete:"off"});
      if (key !== "email") field.inputMode = "tel";
      values[key]=field;container.append(label);
    }
    container.append(el("small","muted","仅填写 QQ 时会生成一个待核的 QQ 邮箱。联系方式单独核对，不派发到用户名目录。"));
    return {container, values, rows:() => Object.entries(values).filter(([,f])=>f.value.trim()).map(([kind,f])=>({kind,value:f.value.trim(),...(kind==="qq"&&!values.email.value.trim()?{derive_email:true}:{})}))};
  }
  function editContacts(load) {
    const form=el("form","task-form"), entry=contactForm(), error=el("p","form-error"), go=el("button","btn primary","保存并核对");
    entry.container.open=true;go.type="submit";form.append(entry.container,error,go);
    const url=base("contacts");
    form.onsubmit=async e=>{
      e.preventDefault();const contacts=entry.rows();if(!contacts.length){error.textContent="请填写至少一项";return}
      go.disabled=true;
      try{await api(url,{contacts});dialog.close();await load();notice("已保存，公开来源正在核对")}catch(err){error.textContent=err.message}finally{go.disabled=false}
    };
    sheet("本机保存","补充联系方式",[form]);
  }
  function contactDetail(c,load) {
    const kids=[fields([["线索",c.masked],["来源",origin(c)],["用途",c.kind==="qq"?"匹配公开作者联系方式，读取腾讯空间公开页":c.kind==="phone"?"核对本人公开资料，对照官方查询回执":"核对公开作者资料与本人导入的注册邮件"]])];
    for (const ck of c.checks) {
      const row=add(el("div","contact-proof"),el("p","",ck.detail),el("small","muted",dt(ck.at,true)));
      if(ck.source)row.append(safeLink(ck.source,sourceName(ck.source)+" ↗"));
      kids.push(row);
    }
    const remove=button("移除这条线索",()=> {
      const go=button("确认移除",wrap(async()=>{await api(base("contacts"),{remove:c.id});dialog.close();await load();notice("已移除线索及其本地凭据")}),"btn secondary");
      sheet("本机线索","移除 "+c.masked,[el("p","dialog-note","该线索的联系核验和导入凭据将一起移除。"),go]);
    },"text-btn");
    kids.push(remove);sheet("注册线索",c.label+" · "+c.masked,kids);
  }
  function officialForm(data,load) {
    const phones=(data.private?.contacts||[]).filter(c=>c.kind==="phone");
    if(!phones.length){editContacts(load);return}
    const sel=select(Object.fromEntries(phones.map(c=>[c.id,c.masked])));
    const [sl,s]=input("回执中的平台名","input",{required:true,maxLength:55,placeholder:"例如 微博"});
    const [cl,c]=input("回执中的关联账号数","input",{type:"number",required:true,min:0,max:999});
    const [dl,d]=input("回执日期","input",{type:"date",required:true,value:new Date().toLocaleDateString("sv-SE")});
    const form=el("form","task-form"),go=el("button","btn primary","保存回执摘录"),err=el("p","form-error");
    go.type="submit";form.append(add(el("label","form-field","对应手机号"),sel),sl,cl,dl,err,go);
    const url=base("official");
    form.onsubmit=async e=>{e.preventDefault();go.disabled=true;try{await api(url,{contact:Number(sel.value),service:s.value,count:Number(c.value),date:d.value});dialog.close();await load();notice("已保存回执摘录")}catch(e){err.textContent=e.message}finally{go.disabled=false}};
    sheet("工信部一证通查","录入本人收到的回执",[form]);
  }
  async function encoded(file){
    const bytes=new Uint8Array(await file.arrayBuffer()), parts=[];
    for(let i=0;i<bytes.length;i+=8192)parts.push(String.fromCharCode(...bytes.subarray(i,i+8192)));
    return btoa(parts.join(""));
  }
  function mailForm(data,load){
    if(!data.private?.contacts.some(c=>c.kind==="email")){editContacts(load);return}
    const file=el("input");file.type="file";file.multiple=true;file.accept=".eml,message/rfc822";file.setAttribute("aria-label","选择 EML 注册邮件");
    const drop=add(el("label","eml-drop"),el("b","","选择邮件，或将 .eml 拖到这里"),el("small","","每封最多 1 MiB，可多选"),file);
    const status=el("p","source-note"),log=el("ol","mail-progress");status.setAttribute("role","status");
    const url=base("mail");let busy=false;
    const run=async files=>{
      if(busy||!files.length)return;
      busy=true;file.disabled=true;log.replaceChildren();let saved=0;
      try {
        for(const [i,f] of Array.from(files).entries()){
          status.textContent="正在读取 "+(i+1)+" / "+files.length;
          let msg;
          try{if(f.size>1048576)throw Error("超出 1 MiB，已跳过");const result=await api(url,{eml:await encoded(f)});saved+=result.saved;msg=result.message}catch(e){msg=e.message}
          log.append(el("li","","第 "+(i+1)+" 封 · "+msg));
        }
        await load();status.textContent="处理 "+files.length+" 封，新增 "+saved+" 条注册凭据";
      } finally {busy=false;file.disabled=false;file.value=""}
    };
    file.onchange=wrap(()=>run(file.files));drop.ondragover=e=>e.preventDefault();drop.ondrop=e=>{e.preventDefault();wrap(run)(e.dataTransfer.files)};
    sheet("个人邮箱 · 本机解析","导入注册邮件",[el("p","dialog-note","选择自己邮箱导出的注册成功或激活通知。核对收件地址后，只保留发件域名、日期、凭据类型和去重标记。"),drop,status,log]);
  }
  function render(data,load){
    const privateData=data.private||{contacts:[],registrations:[]}, panel=el("div","contact-layout");
    const section=el("article","archive-card");
    section.append(add(el("div","trail-title"),add(el("div"),el("h3","","我的联系方式"),el("p","muted","展开任一线索，查看匹配位置、访问状态与原始来源。")),button("补充线索",()=>editContacts(load),"btn secondary")));
    if(!privateData.contacts.length)section.append(el("p","blank-note","添加自己的手机号、QQ 或邮箱即可建立本地核对记录。"));
    for(const c of privateData.contacts){
      const matched=c.checks.filter(m=>m.state==="matched").length,summary=c.checks.find(m=>m.state==="scope"),shell=c.checks.find(m=>["wall","unavailable","unverified"].includes(m.state));
      const b=button("",()=>contactDetail(c,load),"contact-row");
      const info=add(el("span"),el("b","",c.label+" · "+c.masked),el("small","",origin(c)),el("p","",summary?.detail||shell?.detail||(c.kind==="phone"?"可录入本人一证通查结果":"等待本人的注册凭据或公开来源")));
      b.append(el("i","contact-dot "+(matched?"matched":"")),info,el("span","contact-count",matched?matched+" 处精确匹配":"查看依据 ↗"));section.append(b);
    }
    panel.append(section);
    const receipts=el("article","archive-card");
    receipts.append(el("h3","","注册凭据"),el("p","muted","注册成功邮件、激活邀请和本人抄录的官方回执分别标记。"));
    const actions=add(el("div","receipt-actions"),button("导入 .eml 注册邮件",()=>mailForm(data,load),"btn primary"),button("录入一证通查回执",()=>officialForm(data,load),"btn secondary"));
    if(privateData.official)actions.append(safeLink(privateData.official,"工信部办理说明 ↗"));
    receipts.append(actions);
    if(!privateData.registrations.length)receipts.append(el("p","blank-note","尚未导入注册记录。回想不起来的平台，可以先在自己的收件箱搜索「注册成功」「激活账号」或「welcome」。"));
    for(const r of privateData.registrations)receipts.append(add(el("div","contact-proof"),el("strong","",r.service+" · "+kindName[r.category]),el("p","",r.detail),el("small","muted",(r.occurred||"日期未提供")+" · "+r.recipient)));
    panel.append(receipts);
    if(data.source_reads?.length){
      const log=el("details","source-ledger");log.append(el("summary","","公开来源核对日志 · "+num(data.source_reads.length)+" 条"));
      for(const s of data.source_reads)log.append(add(el("div","ledger-row"),el("small","mono",dt(s.at)),el("span","",s.detail),safeLink(s.source,sourceName(s.source)+" ↗")));
      panel.append(log);
    }
    return panel;
  }
  return {summary,contactForm,contactDetail,render,origin,name};
})();
