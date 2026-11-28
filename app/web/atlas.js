"use strict";
const scene={focus:"",hover:"",playing:false,progress:[0,0,0],motion:matchMedia("(prefers-reduced-motion: reduce)"),invalidate(){}};
const Atlas=(()=>{
  const $=id=>document.getElementById(id);
  const engines={sherlock:"Sherlock",aliens:"Aliens Eye",maigret:"Maigret"};
  const scopes={all:"完整目录",china:"中文优先",common:"常用社区",site:"指定站点",retry:"异常重试",personal:"个人注册线索"};
  const labels={dispatch:"派发",start:"开始处理",found:"命中",maybe:"可能",miss:"未匹配",error:"异常",skip:"跳过",clue:"关联线索",note:"阶段",output:"工具输出"};
  const states={queued:"排队中",running:"查询中",stopping:"停止中",done:"已完成",failed:"失败",interrupted:"已中断",cancelled:"已停止"};
  const S={id:"",job:null,agents:{},activity:{},events:[],filters:{engine:"",status:"",q:""},cursors:[null],page:0,more:false,paused:false,logRequest:0,history:[],busy:false,engineDialog:""};
  const el=(tag,cls="",value)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(value!==undefined)n.textContent=value;return n};
  const add=(n,...kids)=>{n.append(...kids);return n};
  const svg=id=>{const ns="http://www.w3.org/2000/svg",s=document.createElementNS(ns,"svg"),u=document.createElementNS(ns,"use");s.setAttribute("class","ico");s.setAttribute("aria-hidden","true");u.setAttribute("href","#i-"+id);s.append(u);return s};
  const button=(label,fn,cls="btn secondary")=>{const b=el("button",cls,label);b.type="button";b.addEventListener("click",fn);return b};
  const num=n=>Number(n||0).toLocaleString("zh-CN");
  const dt=(sec,full=false)=>sec?new Date(sec*1000).toLocaleString("zh-CN",{timeZone:"Asia/Shanghai",...(full?{year:"numeric",month:"2-digit",day:"2-digit"}:{}),hour:"2-digit",minute:"2-digit",second:"2-digit",hour12:false}):"—";
  const active=t=>["queued","running","stopping"].includes(t.state);
  const stateName=s=>states[s]||s;
  const fmtSeconds=v=>v==null?"—":Number(v).toFixed(2)+" s";
  const safeLink=(href,label,cls="outlink")=>{const a=el("a",cls,label);try{const u=new URL(href,location.href);if(["http:","https:"].includes(u.protocol)){a.href=u.href;a.target="_blank";a.rel="noopener noreferrer"}}catch{}return a};
  let noticeTimer;
  function notice(msg){$("notice").hidden=false;$("notice").textContent=msg;clearTimeout(noticeTimer);noticeTimer=setTimeout(()=>{$("notice").hidden=true},5500)}
  async function api(path,body){
    const opt=body===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json","X-Panel-Request":"1"},body:JSON.stringify(body)};
    const r=await fetch(path,{...opt,cache:"no-store"});
    const data=await r.json();if(!r.ok)throw Error(data.error||"读取失败");return data;
  }
  const base=(path="")=>"/api/jobs/"+S.id+(path?"/"+path:"");
  const wrap=fn=>async(...args)=>{try{await fn(...args)}catch(e){notice(e.message)}};
  const dialog=$("inspector");
  function sheet(kicker,title,kids=[],engine=""){
    $("dialog-kicker").textContent=kicker;
    const h=el("h2","dialog-title",title);h.id="dialog-title";
    $("dialog-body").replaceChildren(h,...kids);
    S.engineDialog=engine;
    if(!dialog.open)dialog.showModal();
  }
  function fields(pairs){const dl=el("dl","dialog-data");for(const [key,val] of pairs){const d=el("dd");d.append(val??"未提供");dl.append(add(el("div"),el("dt","",key),d))}return dl}
  function tag(status){return add(el("span","verdict v-"+status),el("i","status-dot"),labels[status]||status)}
  function setFilter(k,val){S.filters[k]=val;S.page=0;S.cursors=[null];if(k==="engine"){scene.focus=val;$("engine-filter").value=val;scene.invalidate();renderSnapshot()}renderTabs();loadLog().catch(e=>notice(e.message))}
  scene.select=e=>setFilter("engine",S.filters.engine===e?"":e);
  function renderTabs(){[...$("status-filters").children].forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.status===S.filters.status)))}
  for(const [name,label] of Object.entries({"":"全部",found:"命中",maybe:"可能",error:"异常",miss:"未匹配",skip:"跳过",dispatch:"派发",start:"开始",clue:"线索",note:"阶段",output:"工具输出"})){
    const b=button(label,()=>setFilter("status",name),"filter-tab");b.dataset.status=name;$("status-filters").append(b)
  }
  const widgets={};
  for(const [key,name] of Object.entries(engines)){
    const row=el("div","engine-row theme-"+key),focus=button("",()=>scene.select(key),"engine-focus"),
          tally=el("span","mono"),pc=el("strong"),last=el("span"),fill=el("i","meter-fill");
    focus.append(add(el("span","engine-ident"),add(el("span","engine-icon"),svg(key)),el("span","engine-name",name)),
      add(el("span","engine-nums"),add(el("span"),pc,tally),last),add(el("span","meter"),fill));
    const inspect=button("",()=>inspectEngine(key),"engine-inspect");inspect.setAttribute("aria-label",name+" 详情与并行站点");inspect.append(svg("right"));
    row.append(focus,inspect);$("engine-list").append(row);widgets[key]={row,focus,pc,tally,last,fill};
    focus.onpointerenter=()=>{scene.hover=key;scene.invalidate()};focus.onpointerleave=()=>{scene.hover="";scene.invalidate()};
  }
  const stat={};
  for(const key of ["found","maybe","error","miss"]){
    const b=button("",()=>{setFilter("status",key);$("receipts").scrollIntoView()},"v-"+key),n=el("b","","0");
    b.append(el("i","status-dot"),el("span","",labels[key]),n);$("field-stats").append(b);stat[key]=n;
  }
  function lanes(task,full=false){
    const working=task.pending.filter(n=>n.state==="checking"),waiting=task.pending.filter(n=>n.state==="queued");
    const item=el("div","work-item theme-"+task.engine);
    const headline=add(el("div","work-head"),el("i","engine-swatch"),el("strong","",engines[task.engine]),el("small","",working.length+" 处理 · "+waiting.length+" 排队"));item.append(headline);
    const siteLine=(names,cls)=>{const group=el("div","site-chips "+cls);for(const n of names){const txt=el("span","",n.site);txt.title=(cls==="working"?"进入处理":"进入队列")+" · "+dt(n.at,true);group.append(txt)}return group};
    if(!working.length&&!waiting.length){item.append(el("p","lane-empty",active(task)?task.phase:"最近回报 · "+(task.last_site||"—")))}
    else{
      item.append(siteLine(full?working:working.slice(0,3),"working"));
      if(full){item.append(el("small","muted","批内等待"),siteLine(waiting,"waiting"))}
      else if(working.length>3){item.append(el("small","muted","另有 "+(working.length-3)+" 个站点处理中"))}
    }
    return item;
  }
  function inspectEngine(key,updating=false){
    const t=S.job?.tasks.find(x=>x.engine===key),agent=S.agents[key]||{};
    if(!t){sheet("工具服务",engines[key],[el("p","dialog-sub","此任务未选择该工具。")]);return}
    const pending=lanes(t,true);
    const elapsed=Math.max(0,Math.floor((t.ended||Date.now()/1000)-(t.started||Date.now()/1000)));
    const groups=[["工具版本",agent.version||"未知"],["状态",stateName(t.state)+" · "+t.phase],["当前网名 / 轮次",(t.handle||"等待")+" / "+(t.round||"—")],
      ["本轮回执",num(t.round_done)+" / "+num(t.round_total)],["全部计划",num(t.done)+" / "+num(t.planned)],["最后回报",t.last_site||"—"],["回报时间",dt(t.last_at,true)],
      ["任务历时",Math.floor(elapsed/3600)+" 时 "+Math.floor(elapsed/60)%60+" 分 "+elapsed%60+" 秒"],
      ["分类",["found","maybe","miss","error","skip"].map(k=>labels[k]+" "+num(t[k])).join(" · ")],
      ["CPU / 内存",(agent.cpu==null?"—":agent.cpu.toFixed(1)+"%")+" / "+(agent.memory?Math.round(agent.memory/1048576)+" MiB":"—")]];
    if(updating && S.engineDialog===key){
      const container=$("dialog-body").querySelector(".engine-live");if(container)container.replaceChildren(fields(groups),pending);return;
    }
    const live=add(el("div","engine-live"),fields(groups),pending),kids=[live,el("p","dialog-note",key==="sherlock"?"Sherlock 的处理列表从请求提交起保留到判定回调；其中可能已有网络响应在等待判定。":"处理列表从工具取出站点起保留到判定回调，包含校验网名、网络等待和解析。")];
    if(active(t))kids.push(button("停止此工具",wrap(async()=>{await api(base("stop"),{engine:key});dialog.close();await poll()})));
    sheet("引擎详情",engines[key],kids,key);
  }
  function renderSnapshot(){
    const j=S.job;
    const tasks=j?.tasks||[],target=tasks.filter(t=>!scene.focus||t.engine===scene.focus);
    const done=target.reduce((n,t)=>n+t.done,0),total=target.reduce((n,t)=>n+t.planned,0);
    const running=tasks.filter(t=>t.state==="running"),activeCount=tasks.filter(active).length;
    $("metadata").replaceChildren(el("span","mono",j?(j.seeds.join(" / ")||j.input):"尚无查询"),el("i"),el("span","",j?(scopes[j.scope]||j.scope):"本地工作台"));
    if(j?.options.origin){const parent=j.options.origin;$("metadata").append(el("i"),safeLink("/?job="+parent.job+"#receipts","源线索 #"+parent.event))}
    if(j?.options.retry_of)$("metadata").append(el("i"),safeLink("/?job="+j.options.retry_of+"#receipts","起始任务 ↗"));
    $("percentage").textContent=(total?100*done/total:0).toFixed(1);
    $("report-count").textContent=num(done)+" / "+num(total);$("field-name").textContent=scene.focus?engines[scene.focus]+" 信号场":"联合信号场";
    $("parallel-count").textContent=running.length+" 路运行";$("clear-engine").hidden=!scene.focus;
    $("run-state").lastElementChild.textContent=!j?"待创建":activeCount?(running.length?"查询中":"排队中"):tasks.every(t=>t.state==="done")?"已完成":"已结束 · 有中断";
    $("run-state").classList.toggle("paused",!activeCount);
    scene.playing=!!running.length;scene.progress=Object.keys(engines).map(k=>{const t=tasks.find(r=>r.engine===k);return t?.planned?Math.min(1,t.done/t.planned):0});scene.invalidate();
    for(const [key,w] of Object.entries(widgets)){
      const t=tasks.find(r=>r.engine===key);const p=t?.planned?Math.round(100*t.done/t.planned):0;
      w.pc.textContent=p+"%";w.tally.textContent=num(t?.done)+" / "+num(t?.planned);w.last.textContent=t?(stateName(t.state)+" · "+(t.last_site||t.phase)):"未选择";
      w.fill.style.width=p+"%";w.focus.setAttribute("aria-pressed",String(scene.focus===key));
    }
    for(const [key,n] of Object.entries(stat))n.textContent=num(target.reduce((s,t)=>s+t[key],0));
    const buckets=S.activity.buckets||Array(30).fill(0),peak=Math.max(1,...buckets);
    $("density").replaceChildren(...buckets.map(n=>{const bar=el("i");bar.style.height=(2+18*n/peak)+"px";bar.title=n+" 条回执 / 10 秒";return bar}));
    $("rate").textContent=num(S.activity.rate);$("lanes").replaceChildren(...tasks.map(t=>lanes(t)));
    $("receipt-count").textContent=num(j?.log_count)+" 条";$("download-report").href=base("report.html");$("download-report").download="个人公开足迹.html";
    if(dialog.open&&S.engineDialog)inspectEngine(S.engineDialog,true);
  }
  function eventSheet(r){
    const info=fields([["事件编号","#"+r.id],["查询引擎",engines[r.engine]],["网名 / 轮次",r.handle+" / "+r.round],
      ["发生时间",dt(r.at,true)],["事件",labels[r.status]],["工具原文",r.raw||"未提供"],["HTTP 状态",r.code],["耗时",fmtSeconds(r.seconds)],["工具置信度",r.score??"未提供"]]);
    const kids=[info,el("p","dialog-note",r.reason||"工具没有附加判定依据。")];if(r.url)kids.push(safeLink(r.url,"打开来源网页 ↗"));
    if(r.status==="clue"&&(r.raw||r.url))kids.push(button("以此线索新建查询",()=>newForm(r.raw||r.url,{job:S.id,event:r.id})));
    sheet("站点原始记录",r.site||labels[r.status],kids);
    if(["found","maybe"].includes(r.status))window.dispatchEvent(new CustomEvent("atlas-log-inspect",{detail:r}));
  }
  async function loadLog(){
    const serial=++S.logRequest,id=S.id;if(!id)return;
    const params=new URLSearchParams({engine:S.filters.engine,status:S.filters.status,q:S.filters.q,limit:"15"});
    if(S.cursors[S.page])params.set("before",S.cursors[S.page]);
    const response=await api(base("events")+"?"+params);if(serial!==S.logRequest||id!==S.id)return;
    S.events=response.events;S.more=response.more;
    const nodes=S.events.map(r=>{
      const tr=el("tr","theme-"+r.engine);tr.dataset.id=r.id;const name=r.site||labels[r.status];
      const site=add(el("td"),add(el("div","site-cell"),el("span","site-stamp",Array.from(name)[0]?.toUpperCase()),
        add(el("span"),el("span","site-name",name),el("span","site-domain",(r.handle||"任务")+" · "+(r.reason||r.url||"回执")))));
      const open=button("",()=>eventSheet(r),"row-open");open.append(svg("right"));open.setAttribute("aria-label","查看记录 #"+r.id+" "+name);
      tr.append(site,add(el("td"),add(el("span","evt-engine"),el("i","engine-swatch"),engines[r.engine])),add(el("td"),tag(r.status)),el("td","td-latency",fmtSeconds(r.seconds)),el("td","td-time",dt(r.at)),add(el("td"),open));
      tr.onclick=e=>{if(!e.target.closest("button"))eventSheet(r)};return tr
    });
    $("records").replaceChildren(...nodes);$("empty").hidden=!!nodes.length;$("empty-title").textContent="没有符合筛选条件的记录";
    $("page-number").textContent="第 "+(S.page+1)+" 页";$("prev-page").disabled=S.page===0;$("next-page").disabled=!S.more;
    $("range-caption").textContent=S.events.length?"本页 "+S.events.length+" 条 · #"+S.events[0].id+" — #"+S.events.at(-1).id:"共 0 条";
  }
  async function switchJob(id){
    if(!id)return;S.id=id;S.job=null;S.page=0;S.cursors=[null];S.events=[];S.paused=false;
    S.filters={engine:"",status:"",q:""};scene.focus="";$("engine-filter").value="";$("search").value="";syncState();renderTabs();
    const u=new URL(location.href);u.searchParams.set("job",id);history.replaceState({}, "",u);
    window.dispatchEvent(new CustomEvent("atlas-job",{detail:id}));await fetchSnapshot(id);await loadLog();
    try{localStorage.setItem("trace-atlas:last-job",id)}catch{}
  }
  async function fetchSnapshot(id){
    const r=await api("/api/jobs/"+id);if(id!==S.id)return;
    const wasActive=S.job?.tasks.some(active);
    S.job=r.job;S.agents=r.agents;S.activity=r.activity;renderSnapshot();
    if(wasActive&&!r.job.tasks.some(active))window.dispatchEvent(new CustomEvent("atlas-finished",{detail:id}));
  }
  async function poll(){
    if(!S.id||S.busy||document.hidden)return;S.busy=true;
    try{await fetchSnapshot(S.id);if(!S.page&&!S.paused&&!dialog.open&&!$("records").contains(document.activeElement))await loadLog();}
    catch(e){$("run-state").lastElementChild.textContent="连接异常";$("run-state").title=e.message}
    finally{S.busy=false}
  }
  function syncState(){$("freeze").setAttribute("aria-pressed",String(S.paused));$("freeze").lastElementChild.textContent=S.paused?"已暂停更新":"自动更新"}
  function input(label,tag="input",props={}){
    const box=el("label","form-field",label),control=el(tag);Object.assign(control,props);box.append(control);return [box,control]
  }
  function select(options){
    const s=el("select");for(const [k,v] of Object.entries(options)){const o=el("option","",v);o.value=k;s.append(o)}return s
  }
  function newForm(seed="",origin=null){
    const f=el("form","task-form");
    const [lab,main]=input("起点 · 网名、公开主页或作品链接","input",{required:true,placeholder:"例如 orbit_lab、GitHub 项目、V2EX 主题",value:seed});
    const [al,alias]=input("其他用过的网名（每行一个）","textarea",{placeholder:"可填中文昵称、旧网名",rows:2});
    const [ol,owner]=input("确认属于我的主页（可选）","input",{type:"url",placeholder:"https://github.com/你的账号"});
    const scope=select({china:"中文优先",common:"常用社区",site:"指定站点",all:"完整目录"}),sl=add(el("label","form-field","查询范围"),scope);
    const [wl,which]=input("站点名称或域名","input",{placeholder:"例如 知乎、gitee.com、GitHub"});wl.hidden=true;scope.onchange=()=>{wl.hidden=scope.value!=="site";which.required=!wl.hidden};
    const tools=el("fieldset","choose-engines");tools.append(el("legend","","并行工具"));
    for(const [key,name] of Object.entries(engines)){const check=el("input");check.type="checkbox";check.checked=true;check.value=key;tools.append(add(el("label"),check,name))}
    const follow=el("input");follow.type="checkbox";const fl=add(el("label","line-check"),follow,"跟进本人主页披露的关联别名");
    const error=el("p","form-error");error.setAttribute("role","alert");const go=el("button","btn primary","开始查询");go.type="submit";
    const contacts=TrailUI.contactForm();contacts.container.oninput=()=>{main.required=!contacts.rows().length};
    f.append(lab,al,ol,contacts.container,sl,wl,tools,fl,error,go);f.onsubmit=async e=>{
      e.preventDefault();go.disabled=true;try{
        const body={input:main.value.trim(),aliases:alias.value.split(/[\n,，、]+/).map(x=>x.trim()).filter(Boolean),
          owner:owner.value.trim(),contacts:contacts.rows(),scope:scope.value,site:which.value.trim(),follow:follow.checked,engines:[...tools.querySelectorAll(":checked")].map(x=>x.value)};
        if(origin)body.origin=origin;
        const r=await api("/api/jobs",body);dialog.close();await switchJob(r.id);
        if(!body.input&&body.contacts.length){document.querySelector("[data-view=contacts]").click();$("report").scrollIntoView()}else{$("overview").scrollIntoView()}
      }catch(err){error.textContent=err.message}finally{go.disabled=false}
    };sheet("本机任务","新建查询",[f]);main.focus();
  }
  async function historyView(older=false){
    const before=older&&S.history.length?"?before="+S.history.at(-1).created:"",r=await api("/api/jobs"+before);
    S.history=older?[...S.history,...r.jobs]:r.jobs;
    const list=el("div","history-list");
    for(const j of S.history){const b=button("",wrap(async()=>{dialog.close();await switchJob(j.id)}),"history-row");
      b.append(el("b","",j.input),el("small","",scopes[j.scope]+" · "+dt(j.created,true)+" · "+num(j.done)+" 份回执"+(j.active?" · 运行中":"")));list.append(b)}
    if(r.jobs.length===40)list.append(button("更早的任务",wrap(()=>historyView(true))));sheet("本地数据库","任务历史",[list]);
  }
  async function about(){
    const h=await api("/api/health"),rows=Object.entries(h.agents).map(([k,a])=>[engines[k],(a.online?"在线":"离线")+" · "+a.version]);
    rows.push(["AI 网关",h.ai.configured?(h.ai.host+" · "+(h.ai.model||"自动选择")):"未启用"]);
    const actions=el("div","sheet-actions");
    if(S.job){
      for(const [path,label] of [["export.json","全部日志 JSON"],["export.csv","全部日志 CSV"],["graph.json","关系图 JSON"],["report.md","报告 Markdown"]]){const a=safeLink(base(path),label,"btn secondary");a.download=path;actions.append(a)}
      if(S.job.tasks.some(active))actions.append(button("停止当前任务",wrap(async()=>{await api(base("stop"),{});dialog.close();await poll()})));
      else if(S.job.tasks.some(t=>t.error))actions.append(button("仅重试异常站点",wrap(async()=>{const r=await api("/api/jobs",{input:S.job.seeds[0]||S.job.input,scope:"retry",retry_of:S.id});dialog.close();await switchJob(r.id)})));
      if(S.job.tasks.some(t=>["interrupted","failed","cancelled"].includes(t.state)))actions.append(button("从断点续查",wrap(async()=>{await api(base("resume"),{});dialog.close();await poll()})));
    }
    actions.append(safeLink("/classic","旧版控制台","btn secondary"));
    sheet("Docker · localhost","本机服务",[fields(rows),actions]);
  }
  $("about").onclick=wrap(about);$("restart").onclick=wrap(()=>historyView());$("toggle-play").onclick=()=>newForm();
  $("close-dialog").onclick=()=>dialog.close();dialog.onclose=()=>{S.engineDialog=""};
  dialog.onclick=e=>{if(e.target===dialog){const b=dialog.getBoundingClientRect();if(e.clientX<b.left||e.clientX>b.right||e.clientY<b.top||e.clientY>b.bottom)dialog.close()}};
  $("clear-engine").onclick=()=>setFilter("engine","");$("engine-filter").onchange=e=>setFilter("engine",e.target.value);
  let timer;$("search").oninput=e=>{clearTimeout(timer);timer=setTimeout(()=>setFilter("q",e.target.value.trim()),200)};
  $("freeze").onclick=()=>{S.paused=!S.paused;syncState();if(!S.paused&&!S.page)loadLog().catch(e=>notice(e.message))};
  $("prev-page").onclick=wrap(async()=>{if(S.page){S.page--;await loadLog()}});
  $("next-page").onclick=wrap(async()=>{if(S.more){S.cursors[S.page+1]=S.events.at(-1).id;S.page++;await loadLog()}});
  document.addEventListener("visibilitychange",()=>{if(!document.hidden)poll()});
  const navObserver=new IntersectionObserver(entries=>{for(const en of entries)if(en.isIntersecting){
    document.querySelectorAll(".navigation a").forEach(a=>{if(a.hash==="#"+en.target.id)a.setAttribute("aria-current","location");else a.removeAttribute("aria-current")});
  }},{rootMargin:"-8% 0px -65% 0px"});
  for(const id of ["overview","receipts","report"])navObserver.observe($(id));
  async function init(){
    const r=await api("/api/jobs");const u=new URL(location.href);
    let last="";try{last=localStorage.getItem("trace-atlas:last-job")||""}catch{}
    const id=u.searchParams.get("job")||last||r.jobs.find(j=>j.active&&j.done)?.id||r.jobs[0]?.id;
    if(id){try{await switchJob(id)}catch(e){notice(e.message);if(r.jobs[0]&&id!==r.jobs[0].id)await switchJob(r.jobs[0].id)}}
    else{renderSnapshot();$("empty").hidden=false;$("empty-title").textContent="新建查询后，这里会出现真实的站点日志";$("report-content").textContent="创建任务后生成足迹档案。"}
    setInterval(poll,1800);
  }
  document.addEventListener("DOMContentLoaded",wrap(init),{once:true});
  return {$,el,add,button,fields,input,select,safeLink,sheet,api,base,notice,wrap,dt,num,S,engines,scopes,labels,newForm,dialog};
})();

