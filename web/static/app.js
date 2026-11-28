"use strict";
const $ = (id) => document.getElementById(id);
const token = document.querySelector('meta[name="xpl-token"]').content;
const state = {catalog:null,runs:[],view:"overview",selected:null,logOffset:0,logText:"",busy:false,detail:null};
const labels = {queued:"等待执行",running:"进行中",cancelling:"停止中",succeeded:"已完成",failed:"失败",cancelled:"已取消",interrupted:"已中断"};
const form = $("run-form");
const field = (name) => form.elements.namedItem(name);
const element = (tag, cls, text) => {const e=document.createElement(tag);if(cls)e.className=cls;if(text!==undefined)e.textContent=text;return e;};
function icon(name){const svg=document.createElementNS("http://www.w3.org/2000/svg","svg"),use=document.createElementNS(svg.namespaceURI,"use");svg.setAttribute("class","icon");svg.setAttribute("viewBox","0 0 24 24");svg.setAttribute("aria-hidden","true");use.setAttribute("href",`#icon-${name}`);svg.append(use);return svg;}
function toast(message){(document.querySelector("dialog[open]")||document.body).append($("toast"));$("toast").textContent=message;$("toast").hidden=false;clearTimeout(toast.timer);toast.timer=setTimeout(()=>$("toast").hidden=true,4500);}
async function api(path, options={}){const response=await fetch(path,{...options,headers:{"X-XPL-Token":token,"Content-Type":"application/json",...(options.headers||{})}});const data=await response.json();if(!response.ok){const error=new Error(data.error||"请求失败");error.status=response.status;throw error;}return data;}
function badge(status){return element("span",`badge ${status}`,labels[status]||({ready:"已配置",pending:"待配置"}[status])||status);}
function localTime(value){return new Date(value).toLocaleString("zh-CN",{month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hour12:false});}
function resultText(run){const m=run.metrics;if("success" in m)return m.success===null?"未知":m.success?"成功":"失败";if(m.protocol_total)return `${m.protocol_passed}/${m.protocol_total} 通过`;if(m.complete===false)return "未完成";if(m.success_rate!==undefined)return `${(m.success_rate*100).toFixed(1)}%${m.budget==="smoke"?" · 快速检查":""}`;return run.status==="succeeded"?"未提供指标":"—";}
const ACTIVE_STATES = new Set(["queued","running","cancelling"]);
const HISTORY_PAGE_SIZE = 20;
let historyPage = 0;
let historySignature = null;
let overviewSignature = null;

function duration(seconds,{estimate=false}={}){
  const value=Math.max(0,Math.floor(seconds));
  if(value<60)return `${Math.max(estimate?1:0,value)} 秒`;
  const minutes=estimate?Math.ceil(value/60):Math.floor(value/60);
  if(minutes<60)return `${minutes} 分钟`;
  const hours=Math.floor(minutes/60);
  if(hours>=24)return `${Math.floor(hours/24)} 天 ${hours%24} 小时`;
  return `${hours} 小时 ${minutes%60} 分钟`;
}
function etaText(run){
  const p=run.progress;
  if(run.status!=="running"||!p||!p.completed||p.completed>=p.total)return "";
  if(p.eta_seconds==null)return "估算剩余时间中";
  const age=(Date.now()-Date.parse(p.sampled_at))/1000;
  if(age>Math.max(45,3*p.seconds_per_unit))return "等待进度更新";
  return `预计剩余 ${duration(p.eta_seconds,{estimate:true})}`;
}
function runProgress(run,{compact=false}={}){
  const p=run.progress;
  const group=element("span",compact?"progress-group compact-progress":"progress-group");
  const stages=element("span","progress-meta");
  if(p?.total>0){
    const count=p.unit==="task"?"任务":run.parameters.kind==="debug"?"次检查":"episodes";
    const current=p.completed.toLocaleString("zh-CN"), total=p.total.toLocaleString("zh-CN");
    const percent=p.completed===p.total?100:Math.floor(100*p.completed/p.total);
    stages.append(element("strong","progress-count",`${current} / ${total} ${count}`));
    stages.append(element("span","progress-percent",`${percent}%`));
    const bar=element("progress","run-progress-bar");
    bar.max=p.total;
    bar.value=p.completed;
    bar.setAttribute("aria-label","评测进度");
    bar.setAttribute("aria-valuetext",`${current} / ${total} ${count}`);
    group.append(stages,bar);
  }
  const timing=element("span","progress-timing");
  const end=Date.parse(run.finished_at)||Date.now(), start=Date.parse(run.started_at);
  if(!compact&&Number.isFinite(start)){
    timing.append(element("span","",`${ACTIVE_STATES.has(run.status)?"已用时":"耗时"} ${duration((end-start)/1000)}`));
  }
  const eta=etaText(run);
  if(eta)timing.append(element("span","progress-eta",eta));
  if(timing.childElementCount)group.append(timing);
  return group;
}
function renderDetailProgress(run){
  const box=$("detail-progress");
  const content=runProgress(run);
  box.hidden=!content.childElementCount;
  box.replaceChildren(content);
}

function benchmarkName(id){
  return state.catalog?.benchmarks.find(benchmark=>benchmark.id===id)?.name||id;
}
function runName(run){
  const p=run.parameters;
  return p.label||`${p.policy} · ${p.task_label||p.task}`;
}
function overviewRun(run,{queue=false}={}){
  const button=element("button",queue?"queue-run":"recent-run");
  button.type="button";
  const details=element("span","run-summary");
  const p=run.parameters;
  details.append(element("strong","",runName(run)),
    element("small","",queue?run.stage:`${benchmarkName(p.benchmark)} · ${localTime(run.finished_at||run.created_at)}`));
  if(queue&&run.progress&&run.status!=="queued")details.append(runProgress(run,{compact:true}));
  button.append(details,badge(run.status));
  if(!queue)button.append(element("span","recent-result",resultText(run)));
  button.append(icon("arrow"));
  button.onclick=()=>openDetail(run.id);
  return button;
}
function renderOverview(){
  const signature=JSON.stringify(state.runs.map(r=>[r.id,r.status,r.updated_at,etaText(r)]));
  if(signature===overviewSignature)return;
  overviewSignature=signature;
  const waiting=state.runs.filter(r=>r.status==="queued").reverse();
  const running=state.runs.filter(r=>r.status==="running"||r.status==="cancelling");
  $("queue-running").textContent=String(running.length);
  $("queue-waiting").textContent=String(waiting.length);
  const queue=$("queue-items");
  queue.replaceChildren();
  for(const run of [...running,...waiting].slice(0,3))queue.append(overviewRun(run,{queue:true}));
  if(!queue.childElementCount)queue.append(element("p","queue-empty","当前没有运行任务"));
  else if(waiting.length+running.length>3){
    const more=element("button","queue-more",`还有 ${waiting.length+running.length-3} 项 · 查看记录`);
    more.onclick=()=>setView("history");queue.append(more);
  }
  const finished=state.runs.filter(r=>!ACTIVE_STATES.has(r.status)).sort((a,b)=>
    (b.finished_at||b.created_at).localeCompare(a.finished_at||a.created_at));
  const latest=finished.find(r=>r.status==="succeeded"&&r.metrics.real_evaluation&&r.metrics.complete&&
    (r.metrics.report_scope==="libero_plus_four_suites"||
      (r.metrics.report_scope==="libero_four_suites"&&r.metrics.budget==="50_trials_per_task"))&&
    Number.isFinite(r.metrics.success_rate));
  const card=$("score-content");
  card.replaceChildren();
  if(latest){
    const m=latest.metrics,p=latest.parameters;
    const head=element("div","score-primary");
    head.append(element("strong","score-number",`${(100*m.success_rate).toFixed(1)}%`),
      element("span","score-meta",`${benchmarkName(p.benchmark)} · ${p.policy}`));
    card.append(head);
    const breakdown=m.perturbations?.length?m.perturbations:m.suites||[];
    const bars=element("div","score-bars");
    for(const row of breakdown){
      if(!Number.isFinite(row.success_rate))continue;
      const line=element("div","score-line");
      const label=row.label||suiteNames[row.suite]?.replace("LIBERO ","")||row.suite;
      const bar=element("meter","score-meter");
      bar.min=0;bar.max=1;bar.value=row.success_rate;
      bar.setAttribute("aria-label",`${label} 成功率`);
      line.append(element("span","",label),bar,element("strong","",`${(100*row.success_rate).toFixed(1)}%`));bars.append(line);
    }
    card.append(bars);
    const open=element("button","text-link",`查看结果 · ${localTime(latest.finished_at||latest.created_at)}`);
    open.append(icon("arrow"));open.onclick=()=>openDetail(latest.id);card.append(open);
  }else{
    const empty=element("div","score-empty");
    empty.append(icon("chart"),element("p","","暂无完整评测"));
    card.append(empty);
  }
  const recent=$("recent-items");
  recent.replaceChildren();
  for(const run of finished.slice(0,3))recent.append(overviewRun(run));
  if(!recent.childElementCount)recent.append(element("p","panel-empty","暂无结束的运行"));
}
function renderHistory(){
  const query=$("run-search").value.trim().toLowerCase();
  const status=$("status-filter").value, benchmark=$("benchmark-filter").value;
  const rows=state.runs.filter(run=>{
    const p=run.parameters;
    const matchesText=[p.label,p.policy,p.task,p.task_label,benchmarkName(p.benchmark),run.id].join(" ").toLowerCase().includes(query);
    const matchesStatus=status==="all"||(status==="failed"?["failed","interrupted"].includes(run.status):
      status==="running"?["running","cancelling"].includes(run.status):run.status===status);
    return matchesText&&matchesStatus&&(benchmark==="all"||p.benchmark===benchmark);
  });
  const pages=Math.max(1,Math.ceil(rows.length/HISTORY_PAGE_SIZE));
  historyPage=Math.min(historyPage,pages-1);
  const start=historyPage*HISTORY_PAGE_SIZE;
  const visible=rows.slice(start,start+HISTORY_PAGE_SIZE);
  const signature=JSON.stringify([query,status,benchmark,historyPage,state.runs.length,rows.length,visible.map(r=>[r.id,r.status,r.updated_at])]);
  if(historySignature===signature)return;
  historySignature=signature;
  const body=$("run-rows");
  body.replaceChildren();
  for(const run of visible){
    const p=run.parameters;
    const row=element("tr");
    const name=element("td"),task=element("td"),statusCell=element("td"),actions=element("td","history-row-actions");
    const open=element("button","run-name",runName(run));
    open.title=runName(run);
    open.setAttribute("aria-label",`查看 ${p.label||p.policy} 运行详情`);
    open.onclick=()=>openDetail(run.id);
    name.append(open,element("div","run-meta",`${p.policy} / ${run.id.slice(0,8)}`));
    task.append(element("div","run-task",benchmarkName(p.benchmark)),
      element("div","subtle",`${p.task_label||p.task} · seed ${p.seed}`));
    statusCell.append(badge(run.status));
    const detail=element("button","row-link");
    detail.type="button";detail.title="打开运行详情";
    detail.setAttribute("aria-label","打开运行详情");detail.append(icon("arrow"));detail.onclick=()=>openDetail(run.id);
    actions.append(detail);
    if(!ACTIVE_STATES.has(run.status)){
      const remove=element("button","row-link delete-link");
      remove.type="button";remove.title="删除记录";remove.setAttribute("aria-label","删除记录");
      remove.append(icon("trash"));remove.onclick=()=>deleteRun(run.id);actions.append(remove);
    }
    row.append(name,task,statusCell,element("td","result-rate",resultText(run)),
      element("td","history-time",localTime(run.created_at)),actions);
    body.append(row);
  }
  $("clear-filters").hidden=!query&&status==="all"&&benchmark==="all";
  $("history-table").hidden=!rows.length;
  $("empty-state").hidden=Boolean(rows.length);
  $("empty-state").querySelector("h3").textContent=state.runs.length?"没有匹配的评测记录":"暂无评测记录";
  $("empty-start").hidden=Boolean(state.runs.length);
  $("record-count").textContent=rows.length?`${start+1}–${start+visible.length} / ${rows.length} 条记录`:"0 条记录";
  $("history-pagination").hidden=pages<2;
  $("history-page").textContent=`${historyPage+1} / ${pages}`;
  $("history-prev").disabled=historyPage===0;
  $("history-next").disabled=historyPage===pages-1;
}
function renderRunViews(){
  $("nav-count").textContent=String(state.runs.length);
  if(state.view==="overview")renderOverview();
  if(state.view==="history")renderHistory();
}
function setView(view){
  state.view=view;
  const titles={overview:"评测概览",history:"评测记录",resources:"资源与接入"};
  for(const button of document.querySelectorAll(".nav-item")){
    const active=button.dataset.view===view;
    button.classList.toggle("active",active);
    if(active)button.setAttribute("aria-current","page");
    else button.removeAttribute("aria-current");
  }
  $("page-title").textContent=titles[view];
  $("overview-view").hidden=view!=="overview";
  $("history-view").hidden=view!=="history";
  $("resources-panel").hidden=view!=="resources";
  $("quick-check").hidden=view!=="overview";
  renderRunViews();
}
function renderCatalog(){
  const cards=$("benchmark-cards");cards.replaceChildren();
  const filter=$("benchmark-filter"), selected=filter.value;
  selectOptions(filter,[{id:"all",label:"全部评测环境"},...state.catalog.benchmarks.map(b=>({id:b.id,label:b.name}))],selected);
  const ready=state.catalog.benchmarks.filter(b=>b.ready).length;
  $("environment-count").textContent=`${ready} / ${state.catalog.benchmarks.length} 已配置`;
  for(const b of state.catalog.benchmarks){
    const card=element("button","benchmark-card"),top=element("div","benchmark-top");
    const mark=element("span","benchmark-initial");mark.append(icon({protocol:"activity",libero:"boxes",libero_plus:"boxes",RoboDojo:"robot",RoboTwin:"robot",real:"chip"}[b.id]));
    top.append(mark,element("strong","benchmark-name",b.name),badge(b.ready?"ready":"pending"));
    const info=b.id==="libero_plus"?"7 类扰动 · 10,030 任务":b.suite_task_counts?`4 Suites · ${Object.entries(b.suite_task_counts).filter(([name])=>name!=="libero_90").reduce((sum,[,count])=>sum+count,0).toLocaleString("zh-CN")} 任务`:b.id==="protocol"?"CPU":b.id==="real"?`${b.tasks.length} 个配置`:`${(b.registered_tasks||[]).length} 个已登记任务`;
    card.append(top,element("p","benchmark-description",info));
    card.onclick=()=>openForm({benchmark:b.id,policy:b.policies[0]||state.catalog.policies[0].id,task:b.default_task||b.tasks[0]||""});cards.append(card);
  }
  const grid=$("policy-grid");grid.replaceChildren();
  for(const p of state.catalog.policies){
    const compatible=state.catalog.benchmarks.filter(b=>b.policies.includes(p.id)&&b.ready);
    const checkpointIds=new Set(p.checkpoints.map(item=>item.id));
    for(const b of state.catalog.benchmarks){
      for(const item of b.checkpoints_by_policy?.[p.id]||[])checkpointIds.add(item.id);
    }
    const card=element("article","policy-card"),head=element("header","policy-heading");
    const mark=element("span","benchmark-initial");
    mark.append(icon("chip"));
    head.append(mark,element("h3","",p.id),badge(compatible.length?"ready":"pending"));
    card.append(head,element("p","policy-checkpoints",`${checkpointIds.size} 个 checkpoint`));
    if(compatible.length){
      const environments=element("ul","policy-environments");
      for(const b of compatible)environments.append(element("li","",b.name));
      card.append(environments);
    }
    grid.append(card);
  }
}
async function refresh(){try{if(!state.catalog){state.catalog=await api("/api/catalog");renderCatalog();historySignature=null;overviewSignature=null;}state.runs=(await api("/api/runs?summary=1")).runs;renderRunViews();$("connection").classList.remove("offline");$("connection").replaceChildren(element("i"),document.createTextNode("服务在线"));$("error-banner").hidden=true;if($("detail-dialog").open&&state.selected)await refreshDetail();}catch(error){$("connection").classList.add("offline");$("connection").replaceChildren(element("i"),document.createTextNode("连接已断开"));$("error-banner").textContent=`连接失败：${error.message}`;$("error-banner").hidden=false;}}
function selectOptions(select,items,value){select.replaceChildren();for(const item of items){const option=element("option","",typeof item==="string"?item:item.label);option.value=typeof item==="string"?item:item.id;select.append(option);}if(items.length===0){const option=element("option","","尚未配置");option.value="";select.append(option);}if(value!==undefined&&[...select.options].some(o=>o.value===value))select.value=value;}
function updateForm(task,checkpoint,scene){
  const b=state.catalog.benchmarks.find(b=>b.id===field("benchmark").value);
  const p=state.catalog.policies.find(p=>p.id===field("policy").value);
  selectOptions(field("task"),b.task_options||b.tasks,task??field("task").value);
  $("task-label").textContent=b.id==="libero_plus"?"评测范围":"评测范围 / 任务集";
  const choices=b.checkpoints_by_policy ? b.checkpoints_by_policy[p.id]||[] : p.checkpoints;
  selectOptions(field("checkpoint"),choices,checkpoint??field("checkpoint").value);
  $("scene-field").hidden=!b.scene_options;
  field("scene").disabled=!b.scene_options;
  selectOptions(field("scene"),b.scene_options||[],scene??field("scene").value);
  const noCheckpoint=["protocol","real"].includes(b.id);
  $("checkpoint-field").hidden=noCheckpoint;field("checkpoint").required=!noCheckpoint;
  $("gpu-fields").hidden=b.id==="protocol"||b.id==="real";
  $("standard-fields").hidden=b.id!=="RoboDojo";
  $("max-steps-field").hidden=b.id!=="real";
  $("episodes-label").textContent=b.id==="protocol"?"协议检查次数":"每任务回合数";
  field("episodes").max=b.max_episodes||50;
  field("episodes").readOnly=b.max_episodes===1;
  if(field("episodes").readOnly)field("episodes").value=1;
  field("episodes").closest("label").hidden=!b.uses_episodes;
  const gaps=[...b.gaps];
  if(!b.policies.includes(p.id))gaps.unshift("当前模型未接入此环境");
  if(!noCheckpoint&&!choices.length)gaps.push("无可用 checkpoint");
  if(b.id==="RoboDojo"&&!state.catalog.policy_environments[p.id])gaps.push(`尚未配置 ${p.id} 的策略环境`);
  $("preflight").classList.toggle("blocked",gaps.length>0);
  $("preflight").hidden=!gaps.length;
  $("preflight").textContent=gaps.join("\n");
  $("submit-run").disabled=gaps.length>0;
  updateBudget();
}
function updateBudget(){
  const b=state.catalog.benchmarks.find(b=>b.id===field("benchmark").value);
  if(b.id==="libero_plus"){
    const count=b.selection_task_counts[field("task").value];
    $("form-hint").textContent=count?`${count.toLocaleString("zh-CN")} 任务 · 每任务 1 次`:"";
  }else if(b.suite_task_counts){
    const selection=field("task").value;
    const suites=selection==="all"?Object.keys(b.suite_task_counts).filter(x=>x!=="libero_90"):selection==="all_with_90"?Object.keys(b.suite_task_counts):[selection];
    const tasks=suites.reduce((sum,suite)=>sum+(b.suite_task_counts[suite]||0),0), trials=Number(field("episodes").value);
    $("form-hint").textContent=`${suites.length} Suites · ${tasks} 任务 × ${trials} 次 · ${tasks*trials} episodes${b.id==="libero"&&trials<50?" · 快速检查":""}`;
  }else if(b.id==="RoboTwin"){
    const tasks=field("task").value==="all"?b.registered_tasks.length:1;
    $("form-hint").textContent=`ALOHA AgileX · ${tasks} 任务 × ${field("episodes").value} 回合`;
  }else if(b.id==="RoboDojo"){
    const count=field("task").value==="all"?b.registered_tasks.length:1;
    $("form-hint").textContent=`${count} 个已登记任务 · 环境默认预算`;
  }else $("form-hint").textContent="";
  $("form-hint").hidden=!$("form-hint").textContent;
}
function openForm(values={}){
  if(!state.catalog)return;form.reset();$("form-error").hidden=true;
  const defaults={...state.catalog.defaults,...values};
  selectOptions(field("policy"),state.catalog.policies.map(p=>p.id),defaults.policy);
  selectOptions(field("benchmark"),state.catalog.benchmarks.map(b=>({id:b.id,label:b.name+(b.ready?"":" · 待配置")})),defaults.benchmark);
  const b=state.catalog.benchmarks.find(b=>b.id===field("benchmark").value);
  for(const [name,value] of Object.entries(b.defaults||{})){
    if(values[name]===undefined)defaults[name]=value;
  }
  if(values.episodes===undefined)defaults.episodes=b.default_episodes||3;
  for(const key of ["label","seed","episodes","policy_gpu","env_gpu","robot","action_type","max_steps"]){if(defaults[key]!==undefined&&defaults[key]!==null)field(key).value=defaults[key];}
  updateForm(values.task??b.default_task??defaults.task,defaults.checkpoint,defaults.scene);$("run-dialog").showModal();
}
form.onsubmit=async event=>{event.preventDefault();const button=$("submit-run");button.disabled=true;$("form-error").hidden=true;const data=Object.fromEntries(new FormData(form));for(const key of ["seed","episodes","policy_gpu","env_gpu","max_steps"])data[key]=Number(data[key]);try{const run=await api("/api/runs",{method:"POST",body:JSON.stringify(data)});$("run-dialog").close();toast("评测已加入队列");await refresh();await openDetail(run.id);}catch(error){$("form-error").textContent=error.message;$("form-error").hidden=false;button.disabled=false;}};
field("policy").onchange=()=>updateForm();
field("benchmark").onchange=()=>{
  const b=state.catalog.benchmarks.find(b=>b.id===field("benchmark").value);
  for(const [name,value] of Object.entries(b.defaults||{}))field(name).value=value;
  field("episodes").value=b.default_episodes||3;
  if(b.policies.length&&!b.policies.includes(field("policy").value))field("policy").value=b.policies[0];
  updateForm(b.default_task);
};
field("task").onchange=updateBudget;field("episodes").oninput=updateBudget;
function activateTab(name){
  for(const button of document.querySelectorAll(".tab")){
    const active=button.dataset.tab===name;
    button.classList.toggle("active",active);
    button.setAttribute("aria-pressed",String(active));
  }
  for(const tab of ["logs","params","files"])$("tab-"+tab).hidden=tab!==name;
  if(name==="files")refreshArtifacts().catch(error=>toast(error.message));
  else $("artifact-video").pause();
}
async function openDetail(id){
  $("detail-progress").hidden=true;
  closeArtifactVideo();
  if(artifactView.id!==id){
    artifactView.signature=null;
    $("artifact-list").hidden=true;
    $("artifact-empty").hidden=true;
  }
  state.selected=id;state.logOffset=0;state.logText="";
  $("log-output").textContent="等待进程输出…";
  activateTab("logs");
  $("detail-dialog").showModal();
  await refreshDetail();
}
async function loadDetail(){const id=state.selected;const run=await api(`/api/runs/${id}?summary=1`);if(id!==state.selected)return;state.detail=run;renderDetailProgress(run);renderEvaluationResults(run);const p=run.parameters;$("detail-id").textContent=`RUN / ${run.id}`;$("detail-title").textContent=p.label||`${p.policy} · ${p.task_label||p.task}`;$("detail-description").textContent=`${p.kind==="debug"?"控制台自检":benchmarkName(p.benchmark)} · ${localTime(run.created_at)} · revision ${run.revision}`;$("detail-status").replaceChildren(badge(run.status));$("detail-stage").textContent=run.stage;$("cancel-run").hidden=!["queued","running","cancelling"].includes(run.status);$("cancel-run").disabled=run.status==="cancelling";$("delete-run").hidden=["queued","running","cancelling"].includes(run.status);$("detail-error").hidden=!run.error;$("detail-error").textContent=run.error||"";$("parameter-output").textContent=JSON.stringify(p,null,2);const metrics=$("detail-metrics");metrics.replaceChildren();for(const [label,value] of [["结果",resultText(run)],["模型",p.policy],["随机种子",p.seed],["预算",p.benchmark==="real"?`${p.max_steps} 控制步`:p.episodes===null?"由基准配置决定":`${p.episodes} ${p.kind==="debug"?"次检查":"episodes / task"}${p.expected_episodes?` · 共 ${p.expected_episodes} 次`:""}`]]){const item=element("div","detail-metric");item.append(element("span","",label),element("strong","",String(value)));metrics.append(item);}const log=await api(`/api/runs/${id}/logs?offset=${state.logOffset}`);if(id!==state.selected)return;state.logOffset=log.offset;if(log.text){state.logText=(state.logText+log.text).slice(-500000);$("log-output").textContent=state.logText;if($("autoscroll").checked)$("log-output").scrollTop=$("log-output").scrollHeight;}if(!$("tab-files").hidden){
    const active=["queued","running","cancelling"].includes(run.status);
    if(artifactView.id!==id||(!artifactView.complete&&(!active||Date.now()-artifactView.fetchedAt>=5000)))await refreshArtifacts();
  }}
const suiteNames = {libero_spatial:"LIBERO Spatial",libero_object:"LIBERO Object",libero_goal:"LIBERO Goal",libero_10:"LIBERO 10",libero_90:"LIBERO 90"};
const artifactView = {id:null, signature:null, complete:false, fetchedAt:0, suite:null, page:0, expanded:new Set()};
function groupArtifacts(files, expectedSuites){
  const suites=new Map(expectedSuites.map(suite=>[suite,new Map()])),other=[];
  for(const file of files){
    if(!file.path.toLowerCase().endsWith(".mp4")){other.push(file);continue;}
    const parts=file.path.split("/"),suiteIndex=parts.indexOf("suites"),legacyIndex=parts.indexOf("Libero");
    const suite=(suiteIndex>=0?parts[suiteIndex+1]:legacyIndex>=0?parts[legacyIndex+1]:null)||"other";
    const videoIndex=parts.lastIndexOf("videos");
    const task=videoIndex>=0&&videoIndex<parts.length-2?parts.slice(videoIndex+1,-1).join("/"):parts.slice(0,-1).join("/")||"未分类";
    if(!suites.has(suite))suites.set(suite,new Map());
    const tasks=suites.get(suite);
    if(!tasks.has(task))tasks.set(task,[]);
    tasks.get(task).push(file);
  }
  const order=Object.keys(suiteNames);
  return {suites:[...suites].sort(([a],[b])=>{
    const rank=name=>order.includes(name)?order.indexOf(name):order.length;
    return rank(a)-rank(b)||a.localeCompare(b);
  }),other};
}
function artifactSize(size){return size<1024?`${size} B`:size<1024*1024?`${(size/1024).toFixed(1)} KB`:`${(size/1024/1024).toFixed(1)} MB`;}
function artifactUrl(id,file){
  return `/api/runs/${id}/files/${file.path.split("/").map(encodeURIComponent).join("/")}`;
}
function closeArtifactVideo(){
  const video=$("artifact-video");
  if(video.hasAttribute("src")){
    video.pause();
    video.removeAttribute("src");
    video.load();
  }
  $("artifact-player").hidden=true;
  $("artifact-placeholder").hidden=false;
  $("artifact-preview").classList.remove("has-video");
  $("artifact-video-error").hidden=true;
  $("artifact-pane").querySelector("[aria-current]")?.removeAttribute("aria-current");
}
function artifactVideoButton(id,file,suite,task){
  const name=file.path.split("/").at(-1);
  const episode=/^episode_(\d+)_(success|fail|failure)\.mp4$/i.exec(name);
  const title=episode?`回合 ${episode[1]}`:name;
  const url=artifactUrl(id,file),video=$("artifact-video");
  const button=element("button","video-artifact");
  button.type="button";button.title=file.path;
  const mark=element("span","clip-play");
  mark.append(icon("play"));
  button.append(mark,element("span","artifact-video-name",title));
  if(episode){
    const success=episode[2].toLowerCase()==="success";
    button.append(element("span",`clip-result ${success?"success":"failure"}`,success?"成功":"失败"));
  }else button.append(element("span","artifact-size",artifactSize(file.size)));
  if(video.getAttribute("src")===url)button.setAttribute("aria-current","true");
  button.onclick=()=>{
    const player=$("artifact-player");
    $("artifact-pane").querySelector("[aria-current]")?.removeAttribute("aria-current");
    button.setAttribute("aria-current","true");
    $("artifact-video-title").textContent=title;
    $("artifact-video-title").title=name;
    $("artifact-video-task").textContent=`${suite} · ${task}`;
    $("artifact-video-error").hidden=true;
    $("artifact-placeholder").hidden=true;
    $("artifact-preview").classList.add("has-video");
    player.hidden=false;
    if(video.getAttribute("src")!==url)video.src=url;
    else if(video.error)video.load();
    video.play().catch(()=>{});
    player.scrollIntoView({block:"nearest"});
  };
  return button;
}
function artifactLink(id,file){
  const row=element("div","artifact");
  const link=element("a","",file.path);
  link.href=artifactUrl(id,file);
  link.target="_blank";link.rel="noopener";link.title=file.path;
  row.append(link,element("span","artifact-size",artifactSize(file.size)));
  return row;
}
async function loadArtifacts(){
  const id=state.selected;
  if(!id)return;
  const detail=state.detail?.id===id?state.detail:null;
  const complete=detail&&!["queued","running","cancelling"].includes(detail.status);
  const result=await api(`/api/runs/${id}/artifacts`);
  if(id!==state.selected)return;
  const params=detail?.parameters;
  const expected=params?.tasks||[];
  const expectedSuites=params?.benchmark?.startsWith("libero")?
    (expected.length?expected:suiteNames[params.task]?[params.task]:[]):[];
  const signature=JSON.stringify([result.files,expectedSuites]);
  artifactView.complete=Boolean(complete);
  artifactView.fetchedAt=Date.now();
  if(artifactView.id===id&&artifactView.signature===signature)return;
  if(artifactView.id!==id)Object.assign(artifactView,{id,suite:null,page:0,expanded:new Set()});
  artifactView.signature=signature;
  const {suites,other}=groupArtifacts(result.files,expectedSuites);
  const hasArtifacts=Boolean(suites.length||other.length);
  $("artifact-list").hidden=!hasArtifacts;
  $("artifact-empty").hidden=hasArtifacts;
  if(!hasArtifacts)return;
  const sections=suites.map(([suite,tasks])=>({
    suite,tasks,count:[...tasks.values()].reduce((sum,files)=>sum+files.length,0),
    label:suiteNames[suite]||(suite==="other"?"其他视频":suite),
  }));
  if(other.length)sections.push({suite:"files",label:"日志与文件",count:other.length});
  if(!sections.some(group=>group.suite===artifactView.suite)){
    artifactView.suite=(sections.find(group=>group.tasks?.size)||sections[0]).suite;
  }
  const nav=$("artifact-nav"),pane=$("artifact-pane");
  nav.replaceChildren();
  const buttons=new Map();
  function renderGroup(){
    pane.replaceChildren();
    const group=sections.find(item=>item.suite===artifactView.suite);
    for(const [key,button] of buttons)button.setAttribute("aria-pressed",String(key===group.suite));
    const showPreview=Boolean(group.tasks&&group.count);
    $("artifact-grid").classList.toggle("with-preview",showPreview);
    $("artifact-preview").hidden=!showPreview;
    if(!showPreview)$("artifact-video").pause();
    if(group.suite==="files"){
      for(const file of other)pane.append(artifactLink(id,file));
      return;
    }
    if(!group.count){pane.append(element("p","subtle","该 suite 暂无视频"));return;}
    const tasks=[...group.tasks].sort(([a],[b])=>a.localeCompare(b,undefined,{numeric:true}));
    const pageSize=25,pages=Math.ceil(tasks.length/pageSize);
    artifactView.page=Math.min(artifactView.page,pages-1);
    const start=artifactView.page*pageSize;
    if(pages>1){
      const pager=element("div","artifact-pager");
      const previous=element("button","button secondary small","上一页");
      const next=element("button","button secondary small","下一页");
      previous.disabled=artifactView.page===0;next.disabled=artifactView.page===pages-1;
      previous.onclick=()=>{artifactView.page--;renderGroup();pane.scrollTop=0;};
      next.onclick=()=>{artifactView.page++;renderGroup();pane.scrollTop=0;};
      pager.append(element("span","",`任务 ${start+1}–${Math.min(start+pageSize,tasks.length)} / ${tasks.length}`),previous,next);
      pane.append(pager);
    }
    for(const [task,files] of tasks.slice(start,start+pageSize)){
      const key=`${group.suite}/${task}`;
      const details=element("details","artifact-task"),summary=element("summary");
      details.open=artifactView.expanded.has(key);
      const taskTitle=task.replaceAll("_"," ");
      summary.append(element("span","artifact-group-title",taskTitle),element("span","artifact-count",`${files.length} 个视频`));
      const videos=element("div","artifact-videos");
      const populate=()=>{
        if(!details.open||videos.childElementCount)return;
        for(const file of files)videos.append(artifactVideoButton(id,file,group.label,taskTitle));
      };
      details.addEventListener("toggle",()=>{
        if(!details.isConnected)return;
        if(details.open)artifactView.expanded.add(key);
        else artifactView.expanded.delete(key);
        populate();
      });
      populate();details.append(summary,videos);pane.append(details);
    }
  }
  for(const group of sections){
    const button=element("button","artifact-group-button");
    if(group.suite==="files")button.classList.add("artifact-files-button");
    button.append(element("span","",group.label),element("span","artifact-count",String(group.count)));
    button.onclick=()=>{artifactView.suite=group.suite;artifactView.page=0;renderGroup();pane.scrollTop=0;};
    buttons.set(group.suite,button);nav.append(button);
  }
  renderGroup();
}
$("cancel-run").onclick=async()=>{try{await api(`/api/runs/${state.selected}/cancel`,{method:"POST",body:"{}"});toast("正在停止");await refresh();}catch(error){toast(error.message);}};
$("clone-run").onclick=()=>{const values=state.detail.parameters;$("detail-dialog").close();openForm({...values,label:values.label?values.label+" · 重跑":""});};
$("close-artifact-video").onclick=()=>{
  const selected=$("artifact-pane").querySelector("[aria-current]");
  closeArtifactVideo();
  if(selected?.getClientRects().length)selected.focus();
  else $("artifact-nav").querySelector('[aria-pressed="true"]')?.focus();
};
$("detail-dialog").addEventListener("close",()=>{if(!$("detail-dialog").open)closeArtifactVideo();});
$("artifact-video").addEventListener("error",()=>{
  if($("artifact-video").error)$("artifact-video-error").hidden=false;
});
document.querySelectorAll("[data-close]").forEach(b=>b.onclick=()=>$(b.dataset.close).close());document.querySelectorAll(".tab").forEach(b=>b.onclick=()=>activateTab(b.dataset.tab));
document.querySelectorAll(".nav-item").forEach(button=>button.onclick=()=>setView(button.dataset.view));
$("open-history").onclick=()=>setView("history");
function resetHistoryPage(){historyPage=0;renderHistory();}
$("run-search").oninput=resetHistoryPage;
$("status-filter").onchange=resetHistoryPage;
$("benchmark-filter").onchange=resetHistoryPage;
$("clear-filters").onclick=()=>{
  $("run-search").value="";$("status-filter").value="all";$("benchmark-filter").value="all";
  resetHistoryPage();$("run-search").focus();
};
$("history-prev").onclick=()=>{historyPage--;renderHistory();};
$("history-next").onclick=()=>{historyPage++;renderHistory();};
$("new-run-btn").onclick=()=>openForm();
$("empty-start").onclick=()=>openForm();
$("quick-check").onclick=quickCheck;
$("refresh-btn").onclick=async()=>{state.catalog=null;await refresh();toast("已刷新");};
refresh();setInterval(()=>{if(!state.busy){state.busy=true;refresh().finally(()=>state.busy=false);}},1500);

function renderEvaluationResults(run){
  const m=run.metrics, box=$("evaluation-results"), body=$("evaluation-rows");
  body.replaceChildren();
  const suites=m.suites||[], tasks=m.coverage==="configured_tasks"?(m.tasks||[]):[];
  const perturbations=m.perturbations||[];
  const rows=perturbations.length?perturbations:[...suites,...tasks];
  $("evaluation-group-label").textContent=perturbations.length?"扰动类型":"任务集 / 任务";
  $("evaluation-budget-label").textContent=perturbations.length?"评测进度":"设置";
  box.hidden=!rows.length;
  for(const unit of rows){
    const row=element("tr");
    const label=unit.label||suiteNames[unit.suite]||unit.suite||unit.task;
    const result=unit.episodes?`${unit.successes} / ${unit.episodes}`:"—";
    const rate=unit.success_rate!==undefined?`${(100*unit.success_rate).toFixed(1)}%`:"—";
    let setting="已登记任务 / 外部预算";
    if(unit.perturbation)setting=`${unit.episodes} / ${unit.expected_episodes}`;
    else if(unit.suite)setting=m.budget==="smoke"?"快速检查":unit.suite==="libero_90"?"扩展 / 预训练集":`${m.trials_per_task??50} 次 / 任务`;
    else if(run.parameters.benchmark==="RoboTwin"&&unit.episodes)setting=`${unit.episodes} 回合`;
    for(const value of [label,result,rate,setting])row.append(element("td","",value));
    body.append(row);
  }
  const note=$("evaluation-note");
  note.textContent=m.complete===false?`已完成 ${suites.length||tasks.length} / ${(m.expected_suites||m.expected_tasks||[]).length} 项`:m.weighted_success_rate!==undefined&&Math.abs(m.weighted_success_rate-m.success_rate)>1e-8?`Suite 平均 ${(m.success_rate*100).toFixed(1)}% · Episode 平均 ${(m.weighted_success_rate*100).toFixed(1)}%`:"";
  if(perturbations.length&&m.complete===false)note.textContent=`已汇总 ${m.episodes} / ${m.expected_episodes} 个任务`;
  note.hidden=!note.textContent;
}

async function quickCheck(){
  const button=$("quick-check");button.disabled=true;
  try{
    const run=await api("/api/runs",{method:"POST",body:JSON.stringify({policy:"demo_policy",benchmark:"protocol",task:"interface_check",episodes:1,seed:0,label:"控制台自检"})});
    toast("自检已加入队列");await refresh();await openDetail(run.id);
  }catch(error){toast(error.message);}finally{button.disabled=false;}
}
async function deleteRun(id){
  if(state.deleting||!window.confirm("永久删除这条运行记录及本地日志、视频和快照？"))return;
  state.deleting=true;$("delete-run").disabled=true;
  try{
    await api(`/api/runs/${id}`,{method:"DELETE"});
    if(state.selected===id){state.selected=null;state.detail=null;$("detail-dialog").close();}
    toast("记录已删除");await refresh();
  }catch(error){toast(error.message);}finally{state.deleting=false;$("delete-run").disabled=false;}
}
$("delete-run").onclick=()=>deleteRun(state.selected);

async function refreshDetail(){
  const id=state.selected;if(!id)return;
  try{await loadDetail();}catch(error){
    if(error.status===404||id!==state.selected){if(id===state.selected){state.selected=null;state.detail=null;$("detail-dialog").close();}return;}
    throw error;
  }
}
async function refreshArtifacts(){
  const id=state.selected;if(!id)return;
  try{await loadArtifacts();}catch(error){if(error.status===404||id!==state.selected)return;throw error;}
}
