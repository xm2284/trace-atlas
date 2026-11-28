"use strict";
(()=>{
  const {$,el,add,button,fields,input,select,safeLink,sheet,api,base,notice,wrap,dt,num,S,dialog}=Atlas;
  const kinds={profile:"主页",project:"公开项目",fork:"派生仓库",post:"公开发言",video:"公开投稿",activity:"公开活动",school:"学校自述",link:"自述链接",note:"本人补充"};
  const stateLabels={owned:"本人确认",linked:"作品关联",candidate:"候选",excluded:"已排除",wall:"访客验证页"};
  const views=new Set(["profile","contacts","map","graph","timeline","accounts"]);
  const R={data:null,id:"",view:views.has(new URL(location.href).searchParams.get("view"))?new URL(location.href).searchParams.get("view"):"profile",serial:0,
    page:0,filter:"",q:"",mapBranch:"project",graphBranch:"owned",branchPage:0,aiBusy:false};
  const content=$("report-content"),NS="http://www.w3.org/2000/svg";
  const refs=ids=>{const box=el("div","refs");for(const i of ids){const b=button("E"+i,()=>showFact(i),"reference");b.setAttribute("aria-label","查看证据 E"+i);box.append(b)}return box};
  const simpleTitle=f=>f.title.replace(/ · \d{7,}$/,"");
  const factById=id=>R.data?.evidence.find(f=>f.id===id);
  const sub=(title,text)=>add(el("div","subhead"),el("h3","",title),el("p","muted",text));
  function showFact(id){
    const f=factById(id);if(!f)return;
    const owner=R.data.accounts.find(a=>a.url===f.owner);
    const pairs=[["记录类型",kinds[f.kind]],["日期",f.occurred?.slice(0,10)||"未提供"],["归属依据",owner?.state==="linked"?owner.review:f.owner?"本人确认的主页":"本人手动补充"],
      ["原始来源",safeLink(f.source,"打开来源 ↗")],["活动 / 作品",safeLink(f.url,"打开公开网页 ↗")]];
    if(f.owner)pairs.push(["本人主页",safeLink(f.owner,new URL(f.owner).hostname+" ↗")]);
    if(f.tags.length)pairs.push(["公开标签",f.tags.join(" · ")]);
    const kids=[el("p","dialog-sub",f.summary||"此条记录没有公开简介。"),fields(pairs)];
    for(const row of owner?.attribution||[])kids.push(safeLink(row.source,row.detail+" ↗"));
    sheet("证据 E"+f.id,simpleTitle(f),kids);
  }
  function accountReview(a){
    const check=a.check;
    const info=fields([["主页",safeLink(a.url,a.url)],["匹配网名",a.aliases.join(" / ")||"本人直接提供"],["归属",stateLabels[a.state]],
      ["工具回执",a.engines.map(k=>Atlas.engines[k]).join(" / ")||"平台接口"],["平台核验",check?.detail||"没有独立的平台核验"],
      ["依据",a.review||"网名及公开网页回执"]]);
    const kids=[info];
    for(const row of a.attribution||[])kids.push(add(el("div","contact-proof"),el("strong","",row.detail),safeLink(row.source,"打开关联依据 ↗")));
    if(a.summary)kids.push(el("p","dialog-note","检测到的公开页面摘录 · "+a.summary));
    const linked=R.data.leads.filter(x=>x.origin===a.url);
    if(linked.length)kids.push(button("查看关联线索（"+linked.length+"）",()=>sheet("从这个主页提取",a.sites[0]||"公开线索",linked.map(l=>button(l.raw||l.url||l.reason,()=>showLead(l),"history-row")))));
    if(check){kids.push(safeLink(check.source,"核验来源 ↗"));kids.push(el("small","muted","这份平台回执保存于 "+dt(check.at,true)))}
    if(new URL(a.url).hostname==="tieba.baidu.com"&&new URL(a.url).searchParams.has("un"))
      kids.push(safeLink("https://tieba.baidu.com/home/main?"+new URLSearchParams({un:new URL(a.url).searchParams.get("un")}),"打开贴吧个人页 ↗"));
    if(a.ids.length){
      const section=el("div","refs");for(const id of a.ids){
        section.append(button("#"+id,wrap(async()=>{
          const data=await api(base("events")+"?before="+(id+1)+"&limit=1");
          const r=data.events[0];if(!r||r.id!==id){notice("找不到原始回执");return}
          sheet("引擎回执 #"+id,r.site,[fields([["工具",Atlas.engines[r.engine]],["网名",r.handle],["判定",Atlas.labels[r.status]],["原文",r.raw||"—"],["HTTP",r.code],["时间",dt(r.at,true)]]),el("p","dialog-note",r.reason)]);
        }),"reference"))
      }kids.push(section);
    }
    const actions=el("div","sheet-actions");
    for(const [state,title] of [["owned","这是我的账号"],["excluded","排除这个账号"],["candidate","撤销归属判断"]]){
      if(state===a.state)continue;
      actions.append(button(title,wrap(async()=>{await api(base("review"),{url:a.url,state});dialog.close();await load();notice("已更新账号归属")}),state==="owned"?"btn primary":"btn secondary"))
    }
    kids.push(actions);sheet("账号复核",a.sites[0]||new URL(a.url).hostname,kids);
  }
  function view(name){
    R.view=name;R.page=0;R.q="";R.filter="";R.branchPage=0;
    const u=new URL(location.href);u.searchParams.set("view",name);history.replaceState({},"",u);draw()
  }
  const buttons=[...document.querySelectorAll(".report-nav button")];for(const b of buttons)b.onclick=()=>view(b.dataset.view);
  function showLead(l){
    const pairs=[["查询网名",l.handle],["来源站点",l.site],["证据",l.reason],["网名线索",l.raw||"未提供"],
      ["归属",l.owner_confirmed?"来自本人确认的主页":"待本人复核"]];
    if(l.origin)pairs.push(["提取来源",safeLink(l.origin,l.origin)]);
    if(l.url)pairs.push(["关联链接",safeLink(l.url,l.url)]);
    const kids=[fields(pairs)];if(l.url||l.raw)kids.push(button("以此线索新建查询",()=>Atlas.newForm(l.raw||l.url,{job:S.id,event:l.id}),"btn primary"));sheet("引擎线索 #"+l.id,l.site,kids);
  }
  function showGroup(group){
    const kids=[el("p","dialog-note",group.reasons.join(" / ")||"工具返回的候选关联")];
    for(const m of group.members)kids.push(add(el("div","history-row"),el("b","",m.site+" · "+m.handle),safeLink(m.url,m.url)));
    sheet("公开主页线索比对","待复核的账号关联",kids);
  }
  window.addEventListener("atlas-log-inspect",event=>{
    if(R.id!==S.id||!R.data)return;
    const a=R.data.accounts.find(v=>v.ids.includes(event.detail.id));if(!a)return;
    const related=R.data.evidence.filter(f=>f.owner===a.url);
    const summary=a.check?.detail||a.review||"仅有引擎回执，尚待本人核对。";
    const box=add(el("div","dialog-note"),el("strong","","归并后的摘要 · "+stateLabels[a.state]),el("p","",summary));
    if(related.length)box.append(el("small","muted","该主页已关联 "+related.length+" 份公开证据。"));
    box.append(button("查看来源与归属",()=>accountReview(a),"text-btn"));$("dialog-body").append(box);
  });
  function updateBusy(active,msg){$("enrich").disabled=active;$("enrich").textContent=active?msg:"刷新公开来源"}
  let reloadTimer;
  async function load(){
    if(!S.id)return;const serial=++R.serial,id=S.id;
    const data=await api("/api/jobs/"+id+"/report");if(serial!==R.serial||id!==S.id)return;
    R.data=data;R.id=id;draw();updateBusy(data.collecting,"正在读取来源…");
    clearTimeout(reloadTimer);if(data.collecting)reloadTimer=setTimeout(()=>load().catch(e=>notice(e.message)),3000);
  }
  function countStrip(c){
    const values=[["本人确认",c.owned],["作品关联主页",c.linked||0],["公开视频",c.video||0],["命中候选",c.candidates]];
    $("profile-counts").replaceChildren(...values.map(([name,n])=>add(el("div"),el("strong","mono",num(n)),el("span","",name))));
    const shortcuts=$("discovery-shortcuts");shortcuts.replaceChildren();
    const jump=(label,dest)=>button(label+" ↗",()=>{view(dest);$("report").scrollIntoView({block:"start"})},"discovery-jump");
    const names=R.data.accounts.filter(a=>a.attribution?.length&&["owned","linked"].includes(a.state)).map(TrailUI.name);
    if(names.length)shortcuts.append(jump(names.join("、")+" 的公开作品","profile"));
    if(R.data.private?.contacts.length)shortcuts.append(jump("我的注册线索","contacts"));
  }
  function draw(){
    for(const b of buttons)b.setAttribute("aria-pressed",String(b.dataset.view===R.view));if(!R.data)return;
    countStrip(R.data.counts);content.replaceChildren();
    if(R.view==="profile")profile();else if(R.view==="contacts")content.append(TrailUI.render(R.data,load));else if(R.view==="timeline")timeline();else if(R.view==="accounts")accounts();else diagram(R.view==="graph");
  }
  function profile(){
    const data=R.data, f=data.evidence,c=data.counts;
    content.append(TrailUI.summary(data,accountReview,showFact,view));
    const grid=el("div","report-grid");
    const lead=el("article","archive-card lead-card");lead.append(sub("作品里出现的主题","来自仓库标题、简介、标签和公开投稿。同名镜像按一个作品统计。"));
    const topics=Object.entries(data.topics);
    if(!topics.length)lead.append(el("p","blank-note","收录本人确认的公开项目后，这里会归纳可追溯的作品主题。"));
    for(const [topic,ids] of topics){
      const row=el("div","topic-row");const bar=el("i");bar.style.width=Math.max(4,100*ids.length/topics[0][1].length)+"%";
      row.append(add(el("div","topic-top"),el("strong","",topic),el("small","mono",ids.length+" 项")),add(el("div","topic-meter"),bar),refs(ids.slice(0,5)));
      if(ids.length>5)row.append(button("全部 "+ids.length+" 份证据",()=>sheet("作品主题",topic,[refs(ids)]),"text-btn"));
      lead.append(row);
    }
    const right=el("div","archive-stack");
    const attrib=el("article","archive-card");attrib.append(sub("身份与公开自述","账号归属由本人确认。"));
    const owned=data.accounts.filter(a=>a.state==="owned");
    for(const a of owned)attrib.append(button(new URL(a.url).hostname+"  /  "+decodeSafe(new URL(a.url).pathname),()=>accountReview(a),"account-confirmed"));
    if(!owned.length)attrib.append(el("p","blank-note","可以在「账号复核」标记自己的主页。"));
    const schools=f.filter(x=>x.kind==="school");
    attrib.append(el("p","source-note",schools.length?("学校自述 · "+schools[0].title):"学校 · 尚无本人明确自述。"));
    if(schools.length)attrib.append(refs(schools.map(x=>x.id)));
    attrib.append(el("p","source-note","公开发言 "+(c.post||0)+" 条 · 派生仓库 "+(c.fork||0)+" 个。"));
    right.append(attrib);
    const aiCard=el("article","archive-card ai-card");aiCard.append(sub("AI 作品回顾","在不同平台的公开项目、视频和发言中抽取最多 36 条。结论可点回证据。联系方式和注册凭据留在本机。"));
    if(data.ai){for(const row of data.ai.insights)aiCard.append(add(el("div","insight"),el("p","",row.text),refs(row.evidence)));aiCard.append(el("small","muted",data.ai.model+" · "+dt(data.ai.at,true)))}
    const gen=button(R.aiBusy?"正在生成…":data.ai?"重新生成摘要":"生成 AI 摘要",wrap(async()=>{
      if(R.aiBusy)return;const id=S.id;R.aiBusy=true;gen.disabled=true;gen.textContent="正在生成…";
      try{await api("/api/jobs/"+id+"/ai",{});if(id===S.id)await load()}finally{R.aiBusy=false;if(id===S.id)draw()}
    }),"btn secondary");gen.disabled=R.aiBusy;aiCard.append(gen);right.append(aiCard);
    grid.append(lead,right);content.append(grid);
    const notes=el("div","source-status");notes.append(el("strong","","数据来源"));
    for(const s of data.sources)notes.append(el("p","",s.message+" · "+dt(s.at,true)));
    for(const retry of data.retries||[])notes.append(add(el("p"),safeLink("/?job="+retry.id+"#receipts","异常站点重试")," · "+(retry.active?"进行中":"已结束")+" · "+num(retry.done)+" 份新回执，"+num(retry.error)+" 份仍异常"));
    if(!data.sources.length)notes.append(el("p","","尚未读取外部公开资料。"));content.append(notes);
  }
  function decodeSafe(v){try{return decodeURIComponent(v)}catch{return v}}
  function controls(options,placeholder,redraw){
    const area=el("div","archive-tools"),s=select(options),q=el("input");s.value=R.filter;q.type="search";q.value=R.q;q.placeholder=placeholder;q.setAttribute("aria-label",placeholder);s.setAttribute("aria-label","档案筛选");
    s.onchange=()=>{R.page=0;R.filter=s.value;redraw()};q.oninput=()=>{R.page=0;R.q=q.value.trim().toLowerCase();redraw()};
    area.append(s,q);return area;
  }
  function pageBlock(items,holder,render,size=12){
    const pages=Math.max(1,Math.ceil(items.length/size));R.page=Math.min(R.page,pages-1);
    const list=el("div");for(const i of items.slice(R.page*size,(R.page+1)*size))list.append(render(i));
    if(!items.length)list.append(el("p","blank-note","当前筛选下没有记录。"));
    const previous=button("上一页",()=>{R.page--;pageBlock(items,holder,render,size)},"pager"),next=button("下一页",()=>{R.page++;pageBlock(items,holder,render,size)},"pager");
    previous.disabled=!R.page;next.disabled=R.page+1>=pages;
    holder.replaceChildren(list,add(el("div","archive-pager"),el("small","muted",num(items.length)+" 条 · "+(R.page+1)+" / "+pages+" 页"),previous,next));
  }
  function timeline(){
    const holder=el("div","archive-card"),rows=el("div");
    const render=()=>{const data=R.data.evidence.filter(f=>(!R.filter||f.kind===R.filter)&&(!R.q||(f.title+f.summary).toLowerCase().includes(R.q)));
      pageBlock(data,rows,f=>{const b=button("",()=>showFact(f.id),"time-node");b.append(el("time","mono",f.occurred?.slice(0,10)||"日期未提供"),el("i"),add(el("span"),el("small","",kinds[f.kind]+" · E"+f.id),el("b","",simpleTitle(f)),el("em","",f.summary||"打开查看来源")));return b})};
    holder.append(sub("公开足迹时间线","仓库采用创建日，发言和活动采用来源记录的发生时间。"),controls({"":"全部类型",...kinds},"搜索作品、发言或摘要",render),rows);content.append(holder);render()
  }
  function accountType(a){return a.state==="candidate"&& !a.found&&a.check?.status!=="exists"?"weak":a.state}
  function accounts(){
    content.append(TrailUI.summary(R.data,accountReview,showFact,view));
    const holder=el("div","archive-card"),rows=el("div");
    const render=()=>{const data=R.data.accounts.filter(a=>(!R.filter||accountType(a)===R.filter)&&(!R.q||(decodeSafe(a.url)+" "+a.sites.join()+" "+a.aliases.join()).toLowerCase().includes(R.q)));
      pageBlock(data,rows,a=>{
        const type=accountType(a),b=button("",()=>accountReview(a),"account-row");
        b.append(el("span","account-key "+type,type==="weak"?"弱信号":stateLabels[a.state]),add(el("span"),el("b","",decodeSafe(a.url)),el("small","",a.check?.detail||a.review||"引擎 "+a.engines.map(k=>Atlas.engines[k]).join(" / "))),el("span","forward","↗"));return b})};
    holder.append(sub("账号归属复核","同一个网址合并展示。作品关联项附作者原文，其余同名项可逐条认领或排除。"),controls({"":"全体记录",linked:"作品关联",owned:"本人确认",candidate:"命中候选",weak:"弱信号",wall:"访客验证页",excluded:"已排除"},"搜索域名、站点或网名",render),rows);content.append(holder);render()
  }
  function branches(graph){
    const d=R.data,arr=(id,name,color,items)=>({id,name,color,items});
    const fact=f=>({label:simpleTitle(f),key:"E"+f.id,open:()=>showFact(f.id),owner:f.owner});
    const acct=a=>({label:decodeSafe(new URL(a.url).hostname+new URL(a.url).pathname),key:a.engines.map(k=>Atlas.engines[k]).join(" · ")||"本人提供",open:()=>accountReview(a)});
    const personal=arr("contacts","个人注册线索","#e5c679",(d.private?.contacts||[]).map(c=>({label:c.label+" · "+c.masked,key:TrailUI.origin(c),open:()=>TrailUI.contactDetail(c,load)})));
    const receipts=arr("registrations","注册凭据","#a3d4d5",(d.private?.registrations||[]).map(r=>({label:r.service,key:r.occurred+" · "+r.recipient,open:()=>sheet("注册凭据",r.service,[el("p","dialog-note",r.detail),fields([["对应线索",r.recipient],["日期",r.occurred||"未提供"]])])})));
    if(graph){
      const result=d.accounts.filter(a=>["owned","linked"].includes(a.state)).map((a,i)=>arr("owner"+i,TrailUI.name(a)+(a.state==="linked"?" · 作品关联":""),"#89d9b5",d.evidence.filter(f=>f.owner===a.url).map(fact)));
      if(personal.items.length)result.push(personal);
      if(receipts.items.length)result.push(receipts);
      for(const alias of d.aliases){result.push(arr("alias"+result.length,alias,"#c4adef",d.accounts.filter(a=>a.aliases.includes(alias)&&a.state==="candidate"&&(a.found||a.check?.status==="exists")).map(acct)))}
      if(d.correlations?.length)result.push(arr("clusters","候选关联","#c1b7df",d.correlations.map(g=>({label:g.members.map(m=>m.site).join(" / "),key:"公开信号相似 · 待复核",open:()=>showGroup(g)}))));
      const mine=d.evidence.filter(f=>!f.owner);if(mine.length)result.push(arr("manual","本人补充","#f9ab80",mine.map(fact)));
      return result;
    }
    const theme=Object.entries(d.topics).map(([k,ids])=>({label:k,key:ids.length+" 项作品",open:()=>sheet("主题与原始来源",k,[refs(ids)])}));
    return [arr("owned","本人主页","#89d9b5",d.accounts.filter(a=>a.state==="owned").map(acct)),
      arr("project","公开作品","#f3aa81",d.evidence.filter(f=>["project","fork","video"].includes(f.kind)).map(fact)),
      arr("activity","活动与发言","#a7bffa",d.evidence.filter(f=>["post","activity"].includes(f.kind)).map(fact)),
      arr("topic","作品主题","#c4adef",theme),arr("self","本人自述","#e5c679",d.evidence.filter(f=>["school","link","note"].includes(f.kind)).map(fact)),
      arr("lead","关联线索","#a3d4d5",(d.leads||[]).map(l=>({label:l.raw||l.site,key:"日志 #"+l.id+" · "+(l.owner_confirmed?"已归属来源":"待核查"),open:()=>showLead(l)}))),...(personal.items.length?[personal]:[]),...(receipts.items.length?[receipts]:[])];
  }
  function v(tag,attrs={},value){const n=document.createElementNS(NS,tag);for(const [k,s] of Object.entries(attrs))n.setAttribute(k,s);if(value!==undefined)n.textContent=value;return n}
  function short(s,n){const a=Array.from(s);return a.length>n?a.slice(0,n-1).join("")+"…":s}
  function diagram(graph){
    const bs=branches(graph),key=graph?"graphBranch":"mapBranch";let selected=bs.find(b=>b.id===R[key])||bs.find(b=>b.items.length)||bs[0];
    if(!selected){content.append(el("div","blank-note","添加本人主页或网名后可以查看图谱。"));return}
    R[key]=selected.id;
    const outer=el("article","graph-card");
    const heading=add(el("div","graph-heading"),sub(graph?"公开关系图谱":"足迹思维导图",graph?"实线表示已确认主页与公开作品。虚线表示网名匹配到的候选账号。":"选择分支展开记录，点末端节点查看原始来源。"));
    const save=safeLink(base("graph.json"),"导出完整图谱 ↗","map-export");save.download="trace-graph.json";heading.append(save);outer.append(heading);
    const pick=el("div","branch-picks");
    for(const b of bs){const btn=button(b.name+"  "+num(b.items.length),()=>{R[key]=b.id;R.branchPage=0;draw()},"branch-button");btn.setAttribute("aria-pressed",String(b===selected));pick.append(btn)}outer.append(pick);
    const svg=v("svg",{viewBox:"0 0 1000 388",role:"group","aria-label":graph?"本人主页、网名与来源之间的关系":"个人足迹思维导图"});
    const buildNode=(x,y,w,h,label,meta,color,fn,opt={})=>{
      const g=v("g",{class:"graph-node"+(fn?" actionable":""),transform:"translate("+x+" "+y+")"});
      g.append(v("title",{},label+" · "+meta),v("rect",{width:w,height:h,rx:opt.root?13:8,fill:opt.root?"#e5e8d8":opt.selected?"#32443d":"#25322d",stroke:opt.selected?color:"#49584e"}));
      g.append(v("rect",{x:0,y:9,width:3,height:h-18,rx:1,fill:color}),v("text",{x:13,y:h>43?21:18,fill:opt.root?"#26342b":"#f2f1e6","font-size":opt.root?16:13,"font-weight":"600"},short(label,opt.cut||32)));
      g.append(v("text",{x:13,y:h>43?39:33,fill:opt.root?"#516057":"#b5bfb1","font-size":10},short(meta,35)));
      if(fn){g.setAttribute("role","button");g.setAttribute("tabindex","0");g.setAttribute("aria-label",label+" "+meta);g.onclick=fn;g.onkeydown=e=>{if(["Enter"," "].includes(e.key)){e.preventDefault();fn()}}}svg.append(g);
    };
    const line=(x,y,xx,yy,color,dashed=false)=>svg.append(v("path",{d:"M"+x+" "+y+" C"+((x+xx)/2)+" "+y+" "+((x+xx)/2)+" "+yy+" "+xx+" "+yy,stroke:color,fill:"none","stroke-width":1.5,"stroke-opacity":.66,...(dashed?{"stroke-dasharray":"4 5"}:{})}));
    const count=6,pages=Math.max(1,Math.ceil(selected.items.length/count));R.branchPage=Math.min(R.branchPage,pages-1);
    const leaves=selected.items.slice(R.branchPage*count,(R.branchPage+1)*count);
    // Limit the visible middle level to a page if many accounts were confirmed. All remain in the selector.
    const mid=bs.length<=6?bs:bs.slice(Math.floor(bs.indexOf(selected)/6)*6,Math.floor(bs.indexOf(selected)/6)*6+6);
    const ypos=(i,n)=>n===1?194:38+i*(312/Math.max(1,n-1));
    const selY=ypos(mid.indexOf(selected),mid.length);
    const unverified=b=>graph&&(b.id.startsWith("alias")||b.id==="clusters");
    for(let i=0;i<mid.length;i++){const b=mid[i];line(209,194,348,ypos(i,mid.length),b.color,unverified(b))}
    for(let i=0;i<leaves.length;i++)line(554,selY,676,ypos(i,leaves.length),selected.color,unverified(selected));
    buildNode(34,164,175,60,R.data.aliases[0]||R.data.input,graph?"本人提供的起点":"个人足迹档案","#e79c70",null,{root:true,cut:17});
    mid.forEach((b,i)=>buildNode(348,ypos(i,mid.length)-22,206,44,b.name,num(b.items.length)+(graph&&b.id.startsWith("alias")?" 个候选账号":" 条记录"),b.color,()=>{R[key]=b.id;R.branchPage=0;draw()},{selected:b===selected,cut:22}));
    leaves.forEach((node,i)=>buildNode(676,ypos(i,leaves.length)-21,288,42,node.label,node.key,selected.color,node.open,{cut:29}));
    if(!leaves.length)svg.append(v("text",{x:670,y:198,fill:"#c6cebf","font-size":14},"此分支尚无记录"));
    outer.append(add(el("div","graph-scroll"),svg));
    const mobileList=el("div","graph-mobile");mobileList.append(el("strong","",selected.name));for(const n of leaves)mobileList.append(button(n.label+"  ·  "+n.key,n.open,"mobile-leaf"));outer.append(mobileList);
    const prev=button("上一组",()=>{R.branchPage--;draw()},"pager"),next=button("下一组",()=>{R.branchPage++;draw()},"pager");
    prev.disabled=!R.branchPage;next.disabled=R.branchPage+1>=pages;outer.append(add(el("div","graph-footer"),el("span","",selected.name+" · "+(R.branchPage+1)+" / "+pages+" 组"),prev,next));content.append(outer);
  }
  $("enrich").onclick=wrap(async()=>{if(!S.id)return;updateBusy(true,"正在读取来源…");try{await api(base("sources"),{});await load()}catch(e){updateBusy(false);throw e}});
  $("add-source").onclick=()=>{if(!S.id)return;const form=el("form","task-form"),kind=select({post:"我的公开发言",video:"核对 B 站投稿作者",link:"我的公开关联链接",school:"我公开自述的学校",note:"其他本人补充"});
    const [tl,t]=input("标题","input",{required:true,maxLength:170}),[ul,u]=input("原始来源网址","input",{required:true,type:"url",placeholder:"https://…"}),
      [dl,d]=input("发生日期（可选）","input",{type:"date"}),[sl,s]=input("原文摘要（可选）","textarea",{rows:3,maxLength:600});
    const error=el("p","form-error"),go=el("button","btn primary","保存证据");go.type="submit";
    kind.onchange=()=>{const video=kind.value==="video";tl.hidden=dl.hidden=sl.hidden=video;t.required=!video;go.textContent=video?"核对视频作者":"保存证据"};
    form.append(add(el("label","form-field","资料类型"),kind),tl,ul,dl,sl,error,go);
    form.onsubmit=async e=>{e.preventDefault();go.disabled=true;try{
      if(kind.value==="video"){const checked=await api(base("videos"),{urls:[u.value]});if(!checked.verified){error.textContent=checked.other?"该视频由另一个空间投稿":"暂未取得可核对的视频资料";return}}
      else await api(base("evidence"),{kind:kind.value,title:t.value,url:u.value,date:d.value,summary:s.value});
      dialog.close();await load();notice("证据已加入档案")}catch(err){error.textContent=err.message}finally{go.disabled=false}};
    sheet("本人提供的资料","补充公开证据",[form]);
  };
  window.addEventListener("atlas-job",()=>{R.data=null;R.page=0;R.filter="";R.q="";R.branchPage=0;clearTimeout(reloadTimer);$("profile-counts").replaceChildren();$("discovery-shortcuts").replaceChildren();content.replaceChildren(el("p","muted","正在读取本机证据…"));load().catch(e=>notice(e.message))});
  let reportVisible=false;
  window.addEventListener("atlas-finished",e=>{if(e.detail===S.id)load().catch(err=>notice(err.message))});
  new IntersectionObserver(es=>{reportVisible=es[0].isIntersecting}).observe($("report"));
  setInterval(()=>{if(reportVisible&&!document.hidden&&!dialog.open&&!R.aiBusy&&["profile","accounts"].includes(R.view)&&!R.q&&R.page===0&&!content.contains(document.activeElement)&&S.job?.tasks.some(t=>t.state==="running")&&!R.data?.collecting)load().catch(()=>{})},18000);
})();

