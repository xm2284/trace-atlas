"use strict";
const byId = id => document.getElementById(id);
const names = {sherlock:"Sherlock", aliens:"Aliens Eye", maigret:"Maigret"};
const letters = {sherlock:"S", aliens:"A", maigret:"M"};
const states = {queued:"排队中", running:"运行中", stopping:"正在停止", done:"已完成",
  cancelled:"已停止", failed:"失败", interrupted:"已中断"};
const labels = {found:"命中主页", maybe:"疑似匹配", miss:"未找到", error:"访问异常", skip:"已跳过", clue:"关联线索", note:"阶段记录",dispatch:"已派发",start:"开始处理",output:"工具输出"};
const scopes = {all:"全部可用公开站点", common:"常用社区", site:"指定站点",china:"中文优先",retry:"异常重试"};
const active = state => ["queued","running","stopping"].includes(state);
const fmt = value => Number(value || 0).toLocaleString("zh-CN");
const esc = value => String(value ?? "").replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[ch]);
const localTime = ts => new Date(ts*1000).toLocaleTimeString("zh-CN",{hour12:false,hour:"2-digit",minute:"2-digit",second:"2-digit"});
const localDate = ts => new Date(ts*1000).toLocaleString("zh-CN",{hour12:false});
function duration(seconds) {
  if (seconds == null) return "—";
  if (seconds < 60) return Math.max(0,Math.floor(seconds))+"s";
  if (seconds < 3600) return Math.floor(seconds/60)+"m "+Math.floor(seconds%60)+"s";
  return Math.floor(seconds/3600)+"h "+Math.floor(seconds%3600/60)+"m";
}
function safeLink(value) {
  try { const url=new URL(value); return ["http:","https:"].includes(url.protocol) ? url.href : ""; }
  catch { return ""; }
}
function text(id,value){byId(id).textContent=value}
function html(id,value){const node=byId(id);if(node._content!==value){node.innerHTML=value;node._content=value}}
// Keep buttons and their keyboard focus alive when only a numeric gauge changes.
function syncCardNode(existing,next){
  if(existing.nodeType!==next.nodeType||existing.nodeName!==next.nodeName){existing.replaceWith(next.cloneNode(true));return}
  if(existing.nodeType===Node.TEXT_NODE){if(existing.data!==next.data)existing.data=next.data;return}
  for(const name of existing.getAttributeNames())if(!next.hasAttribute(name))existing.removeAttribute(name);
  for(const name of next.getAttributeNames()){
    const value=next.getAttribute(name);
    if(existing.getAttribute(name)!==value)existing.setAttribute(name,value);
  }
  for(let i=0;i<next.childNodes.length;i++){
    if(i<existing.childNodes.length)syncCardNode(existing.childNodes[i],next.childNodes[i]);
    else existing.append(next.childNodes[i].cloneNode(true));
  }
  while(existing.childNodes.length>next.childNodes.length)existing.lastChild.remove();
}
function updateCards(markup){
  const container=byId("cards");
  if(container._content===markup)return;
  if(!container.children.length){html("cards",markup);return}
  const next=document.createElement("template");next.innerHTML=markup;
  Array.from(next.content.children).forEach((child,i)=>syncCardNode(container.children[i],child));
  container._content=markup;
}
function show(id,yes){byId(id).hidden=!yes}
async function api(path,body) {
  const options=body?{method:"POST",headers:{"Content-Type":"application/json","X-Panel-Request":"1"},body:JSON.stringify(body)}:{};
  const response=await fetch(path,{...options,cache:"no-store",signal:AbortSignal.timeout(8000)});
  const result=await response.json();
  if(!response.ok) throw Object.assign(new Error(result.error || "无法更新数据"),{status:response.status});
  return result;
}
let selected="", current=null, workers={}, mode="monitor", frozen=false, pausedEngine=null, lastDiscovery=0;
let pages=[null], eventData=[], moreEvents=false, loadedHistory=[], revision=0, inFlight=false, refreshRequested=false, forceFeed=true;
function connected(ok){const el=byId("connection");el.className="chip "+(ok?"online":"offline");el.innerHTML=ok?"<i></i>实时连接":"<i></i>连接中断"}
function notice(msg){text("notice",msg); show("notice",Boolean(msg))}
function statusOf(tasks) {
  if(tasks.some(t=>t.state==="running")) return "running";
  if(tasks.some(t=>t.state==="stopping")) return "stopping";
  if(tasks.some(t=>t.state==="queued")) return "queued";
  if(tasks.every(t=>t.state==="done")) return "done";
  if(tasks.some(t=>t.state==="failed")) return "failed";
  if(tasks.some(t=>t.state==="interrupted")) return "interrupted";
  return "cancelled";
}
function paintWorkers(){
  html("agents",Object.entries(names).map(([key,name])=>{
    const a=workers[key];
    return '<div class="side-agent"><i class="dot '+(a?.online?"online":"")+'"></i><span>'+name+'</span><small title="'+(a?.online?"最近收到心跳":"未收到心跳")+'">'+(a?.online?"v"+esc(a.version):"离线")+'</small></div>';
  }).join(""));
}
function card(key,task) {
  const agent=workers[key];
  const phase=task&&active(task.state)&&!agent?.online ? "等待引擎心跳 · "+task.phase : task?.phase || (current?"本次未选择此工具":(agent?.online?"引擎就绪，等待查询":"正在等待引擎"));
  const tag=task ? states[task.state] : (current?"未参与":"待命");
  const percent=task?.round_total ? Math.min(100,Math.floor(task.round_done*100/task.round_total)) : null;
  const round=task?.round ? "第 "+task.round+" 轮 · "+task.handle : "尚未开始本轮";
  const age=task?.started ? duration((task.ended || Date.now()/1000)-task.started) : "—";
  const last=task?.last_site ? "最近回报 "+task.last_site+(task.last_at?" · "+localTime(task.last_at):"") : "尚无站点回报";
  const counters=[["found","命中"],["maybe","疑似"],["miss","未找到"],["error","异常"],["skip","跳过"]];
  const mem=agent?.online&&agent.memory!=null?Math.round(agent.memory/1048576)+" MiB":"—";
  const cap=agent?.cap?Math.round(agent.cap/1048576)+" MiB":"—";
  const cpu=agent?.online&&agent.cpu!=null?agent.cpu.toFixed(1)+"%":"—";
  return '<article class="engine-card '+key+'"><div class="card-head"><div class="card-name"><span class="monogram">'+letters[key]+'</span><h3>'+names[key]+'</h3></div><span class="tag '+esc(task?.state)+'">'+esc(tag)+'</span></div>'+
    '<div class="phase">'+esc(phase)+'</div><div class="progress-label"><span><b>'+fmt(task?.round_done)+'</b> / '+(task?.round_total?fmt(task.round_total):"—")+'</span><span>'+(percent==null?"—":percent+"%")+'</span></div>'+
    '<div class="track" role="progressbar" aria-label="'+names[key]+' 本轮进度" aria-valuemin="0" aria-valuemax="100" '+(percent!=null?'aria-valuenow="'+percent+'"':'')+'><i style="width:'+(percent||0)+'%"></i></div>'+
    '<div class="card-tallies">'+counters.map(([k,caption])=>'<span>'+caption+'<b>'+fmt(task?.[k])+'</b></span>').join("")+'</div>'+
    '<div class="card-bottom"><div><span title="'+esc(round)+'">'+esc(round)+' · '+age+'</span><span title="'+esc(last)+'">'+esc(last)+'</span></div>'+
    (task&&active(task.state)&&task.state!=="stopping"?'<button data-stop="'+key+'" aria-label="停止 '+names[key]+'">停止</button>':'')+'</div>'+
    '<div class="resource-line"><span title="容器 CPU 占用，100% 表示一个逻辑核">CPU '+cpu+'</span><span title="容器当前内存，包含缓存；上限 '+cap+'">内存 '+mem+'</span>'+
    (task?.batch?'<button data-batch="'+key+'" aria-label="查看 '+names[key]+' 的站点批次">查看批次 ›</button>':"")+'</div></article>';
}
function paintCurrent(job,activity={}) {
  current=job;
  const tasks=job?.tasks || [];
  const total=key=>tasks.reduce((s,t)=>s+(t[key]||0),0);
  const state=job?statusOf(tasks):"";
  text("target",job?.input || "尚未开始查询");
  text("task-state",states[state]||"");
  byId("task-state").className="tag "+state;
  text("target-meta",job ? localDate(job.created)+" · "+scopes[job.scope]+(job.site?" / "+job.site:"")+" · "+tasks.length+" 个工具" : "使用自己的网名或公开主页创建任务。");
  show("seed-note",Boolean(job?.seed_note));text("seed-note",job?.seed_note || "");
  show("export-wrap",Boolean(job));show("stop-job",tasks.some(t=>t.state==="running"||t.state==="queued"));
  text("m-done",fmt(total("done")));text("m-total",total("total")?"已展开 "+fmt(total("total"))+" 次站点检查":"计划数量待加载");
  text("m-found",fmt(total("found")));text("m-maybe",fmt(total("maybe"))+" 条疑似");
  text("m-error",fmt(total("error")));text("m-miss",fmt(total("miss"))+" 条未找到");
  text("m-rate",fmt(activity.rate));const values=activity.buckets || Array(30).fill(0);const highest=Math.max(...values,1);
  html("activity",values.map(n=>'<i class="'+(n?"":"zero")+'" style="height:'+Math.max(2,Math.round(n*26/highest))+'px"></i>').join(""));
  updateCards(Object.keys(names).map(k=>card(k,tasks.find(t=>t.engine===k))).join(""));
  paintWorkers();
}
function paintEvents(data={events:[],more:false}){
  eventData=data.events;moreEvents=data.more;
  html("rows",eventData.map(r=>'<tr data-id="'+r.id+'"><td>'+localTime(r.at)+'</td><td><span class="row-tool '+r.engine+'"><i class="dot"></i>'+names[r.engine]+'</span></td>'+
    '<td><span class="row-name">'+esc(r.site || r.reason)+'<small>'+esc(r.site?(r.handle+" · 第 "+r.round+" 轮"):r.handle)+'</small></span></td><td><span class="badge '+r.status+'">'+labels[r.status]+'</span></td>'+
    '<td>'+(r.seconds==null?"—":Number(r.seconds).toFixed(2)+"s")+'</td><td><button class="row-open" aria-label="'+esc((r.site||"阶段")+"记录详情")+'">›</button></td></tr>').join(""));
  show("empty-events",!eventData.length);
  const empty=byId("empty-events");
  empty.querySelector("strong").textContent=current ? "当前没有匹配记录":"等待站点记录";
  empty.querySelector("small").textContent=current?"等待工具回报，或调整上面的筛选条件。":"开始查询后，三个工具的结果会依次出现在这里。";
  text("page-info",eventData.length?"第 "+pages.length+" 页 · "+eventData.length+" 条记录":"0 条记录");
  byId("newer").disabled=pages.length===1;byId("older").disabled=!moreEvents;
}
function listQuery(){
  const q=new URLSearchParams();
  for(const [key,id] of [["engine","engine-filter"],["status","status-filter"],["q","site-query"]])
    if(byId(id).value)q.set(key,byId(id).value);
  if(pages.at(-1))q.set("before",pages.at(-1));
  return q.toString();
}
async function poll(){
  if(inFlight){refreshRequested=true;return}
  inFlight=true; const rev=revision, id=selected;
  try{
    if(mode!=="monitor"||!id){
      const data=await api("/api/health");
      if(rev===revision){workers=data.agents;paintWorkers();if(mode==="monitor")paintCurrent(null);connected(true)}
      if(mode==="monitor"&&!selected&&Date.now()-lastDiscovery>5000){
        lastDiscovery=Date.now();
        const list=await api("/api/jobs");
        if(rev===revision&&list.jobs.length)monitor(list.jobs[0].id);
      }
    }else{
      const list=!frozen || forceFeed;
      const [data,feed]=await Promise.all([api("/api/jobs/"+id),list?api("/api/jobs/"+id+"/events?"+listQuery()):Promise.resolve(null)]);
      if(rev===revision){workers=data.agents;paintCurrent(data.job,data.activity);if(feed){paintEvents(feed);forceFeed=false}connected(true)}
    }
    if(rev===revision)text("refresh-time","更新于 "+localTime(Date.now()/1000));
  }catch(e){
    if(rev===revision&&e.status===404&&id){monitor("");notice("原任务链接已失效，已返回工作台。")}
    else if(rev===revision){connected(false);text("refresh-time","等待重新连接");}
  }finally{inFlight=false;if(refreshRequested){refreshRequested=false;queueMicrotask(poll)}}
}
function resetFeed(){
  revision++;pages=[null];frozen=false;byId("freeze").setAttribute("aria-pressed","false");text("freeze","Ⅱ  暂停滚动");
  forceFeed=true;poll();
}
function monitor(id,updateUrl=true){
  mode="monitor";selected=id||"";current=null;paintCurrent(null);paintEvents();
  text("page-title","实时监控");document.title="迹查 · 实时监控";show("monitor",true);show("history",false);
  byId("nav-monitor").classList.add("active");byId("nav-history").classList.remove("active");
  if(updateUrl)window.history.replaceState(null,"",selected?"#job-"+selected:"#monitor");
  byId("engine-filter").value="";byId("status-filter").value="";byId("site-query").value="";
  notice("");resetFeed();
}
async function loadHistory(more=false){
  const last=more && loadedHistory.at(-1);
  const data=await api("/api/jobs"+(last?"?before="+last.created:""));
  if(mode!=="history")return;
  loadedHistory=more?loadedHistory.concat(data.jobs):data.jobs;
  html("history-list",loadedHistory.length ? loadedHistory.map(j=>'<button class="history-row" data-job="'+esc(j.id)+'"><div><strong>'+esc(j.input)+'</strong><small>'+localDate(j.created)+' · '+scopes[j.scope]+' · '+j.tools+' 个工具</small></div><span>'+fmt(j.done)+' 条回报 · '+fmt(j.found)+' 条命中<br>'+(j.active?"任务进行中":"已结束")+' ›</span></button>').join("")
    : '<div class="empty"><strong>还没有任务</strong><small>完成和停止的查询都会保存在这里。</small></div>');
  show("history-more",data.jobs.length===40);
}
function historyView(){
  mode="history";revision++;text("page-title","任务历史");document.title="迹查 · 任务历史";
  byId("nav-monitor").classList.remove("active");byId("nav-history").classList.add("active");
  show("monitor",false);show("history",true);window.history.replaceState(null,"","#history");notice("");
  loadHistory().catch(e=>notice(e.message));
}
function details(r){
  const pairs=[["查询工具",names[r.engine]],["结果",labels[r.status]],["用户名",r.handle],["轮次",r.round],["回报时间",localDate(r.at)],
    ["用时",r.seconds==null?"—":r.seconds+" 秒"],["HTTP 状态",r.code??"未提供"],["置信度",r.score==null?"未提供":r.score+"%"],["原始判定 / 线索",r.raw||"—"]];
  const url=safeLink(r.url);
  text("detail-title",r.site||"阶段记录");
  html("detail-body",'<dl class="detail-fields">'+pairs.map(([k,v])=>'<div><dt>'+k+'</dt><dd>'+esc(v)+'</dd></div>').join("")+'</dl>'+
    '<div class="detail-label">工具依据</div><p class="detail-evidence">'+esc(r.reason||"工具未提供进一步说明")+'</p>'+
    (url?'<div class="detail-label">公开链接</div><p class="detail-url"><a class="inline-link" target="_blank" rel="noopener noreferrer" href="'+esc(url)+'">'+esc(url)+' ↗</a></p>':"")+
    (r.status==="clue"&&r.raw?'<button id="use-clue" class="ghost small">用这个网名新建查询</button>':""));
  byId("detail-dialog").showModal();
  byId("use-clue")?.addEventListener("click",()=>{byId("detail-dialog").close();compose(r.raw)});
}
function batchDetails(key){
  const task=current?.tasks.find(t=>t.engine===key);
  if(!task?.batch)return;
  const batch=task.batch;
  text("detail-title",names[key]+" · 最近派发的批次");
  html("detail-body",'<p class="batch-meta">第 '+task.round+' 轮 · '+esc(task.handle)+' · 站点 '+fmt(batch.first)+'–'+fmt(batch.last)+' / '+fmt(task.round_total)+'</p>'+
    '<div class="site-chips">'+batch.sites.map(s=>'<span>'+esc(s)+'</span>').join("")+'</div>');
  byId("detail-dialog").showModal();
}
function configureForm(){
  const singled=byId("scope").value==="site";
  show("site-field",singled);byId("specific-site").required=singled;
  show("follow-field",/^https?:\/\//i.test(byId("seed").value.trim()));
}
function compose(value=""){
  byId("compose").reset();byId("seed").value=value;text("form-error","");configureForm();
  byId("compose-dialog").showModal();byId("seed").focus();
}
function askStop(engine=null){
  pausedEngine=engine;text("cancel-title",engine?"停止 "+names[engine]:"停止整个任务");
  text("cancel-description",engine?"这个工具将停止查询。已经收到的记录可以继续查看。":"三个工具中仍在排队和运行的查询将停止。已经收到的记录可以继续查看。");
  byId("cancel-dialog").showModal();
}
byId("new-job").onclick=()=>compose();
byId("scope").onchange=configureForm;byId("seed").oninput=configureForm;
byId("compose").onsubmit=async ev=>{
  ev.preventDefault(); const form=new FormData(ev.target);const submit=byId("submit-job");submit.disabled=true;
  try{const result=await api("/api/jobs",{input:String(form.get("input")).trim(),scope:form.get("scope"),engines:form.getAll("engines"),site:form.get("site"),follow:!byId("follow-field").hidden&&byId("follow").checked});
    byId("compose-dialog").close();monitor(result.id);window.scrollTo({top:0});
  }catch(e){text("form-error",e.message)}finally{submit.disabled=false}
};
for(const b of document.querySelectorAll("[data-close]"))b.onclick=()=>b.closest("dialog").close();
byId("cards").onclick=ev=>{const el=ev.target.closest("[data-stop],[data-batch]");if(el?.dataset.stop)askStop(el.dataset.stop);else if(el?.dataset.batch)batchDetails(el.dataset.batch)};
byId("stop-job").onclick=()=>askStop();byId("confirm-stop").onclick=async()=>{
  try{await api("/api/jobs/"+selected+"/stop",pausedEngine?{engine:pausedEngine}:{});byId("cancel-dialog").close();poll()}
  catch(e){byId("cancel-dialog").close();notice(e.message)}
};
byId("export").onchange=ev=>{if(ev.target.value&&selected){const a=document.createElement("a");a.href="/api/jobs/"+selected+"/export."+ev.target.value;a.download="";a.click()}ev.target.value=""};
byId("rows").onclick=ev=>{const row=ev.target.closest("[data-id]");if(row){const r=eventData.find(x=>x.id===Number(row.dataset.id));if(r)details(r)}};
byId("freeze").onclick=()=>{frozen=!frozen;revision++;byId("freeze").setAttribute("aria-pressed",String(frozen));text("freeze",frozen?"▶  恢复更新":"Ⅱ  暂停滚动");if(!frozen)poll()};
byId("older").onclick=()=>{if(!eventData.length||!moreEvents)return;pages.push(eventData.at(-1).id);revision++;forceFeed=true;poll()};
byId("newer").onclick=()=>{if(pages.length>1){pages.pop();revision++;forceFeed=true;poll()}};
["engine-filter","status-filter"].forEach(id=>byId(id).onchange=resetFeed);
let delay;byId("site-query").oninput=()=>{clearTimeout(delay);delay=setTimeout(resetFeed,180)};
byId("nav-history").onclick=historyView;byId("nav-monitor").onclick=async()=>{if(selected)monitor(selected);else{try{monitor((await api("/api/jobs")).jobs[0]?.id)}catch(e){notice(e.message)}}};
byId("refresh-history").onclick=()=>loadHistory().catch(e=>notice(e.message));byId("history-more").onclick=()=>loadHistory(true).catch(e=>notice(e.message));
byId("history-list").onclick=ev=>{const row=ev.target.closest("[data-job]");if(row)monitor(row.dataset.job)};
async function init(){
  try{
    if(location.hash==="#history")historyView();
    else{const id=location.hash.match(/^#job-([a-f0-9]{16})$/)?.[1];monitor(id||(await api("/api/jobs")).jobs[0]?.id||"")}
  }catch(e){monitor("");connected(false);notice("连接本机服务失败，正在重试。")}
  setInterval(()=>{if(!document.hidden)poll()},1000);
  document.addEventListener("visibilitychange",()=>{if(!document.hidden)poll()});
  window.addEventListener("hashchange",()=>{
    if(location.hash==="#history"){historyView();return}
    const id=location.hash.match(/^#job-([a-f0-9]{16})$/)?.[1];
    if(id||location.hash==="#monitor")monitor(id||"");
  });
}
init();
