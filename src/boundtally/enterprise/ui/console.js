"use strict";
const $ = id => document.getElementById(id);
const pages = ["Overview","Activity","Reviews","Reconciliation","Offline budgets","Policy","Audit export"];
const icons = ["M3 3h7v7H3zm11 0h7v7h-7zM3 14h7v7H3zm11 0h7v7h-7z","M2 12h5l3-8 4 16 3-8h5","M20 13v7H4V4h10m-6 7 4 4L22 5","M3 8h17l-5-5M21 16H4l5 5","M3 4h18v12H3zM8 20h8m-4-4v4","M3 7h5m4 0h9M3 17h11m4 0h3M8 4h4v6H8zm6 10h4v6h-4z","M12 3v12m-5-5 5 5 5-5M4 15v6h16v-6"];
let token="", state=null, page=0, busy=false, expiryTimer, snapshotTime=0;
function el(tag,text="",cls=""){
  const n=document.createElement(tag);
  if(cls)n.className=cls;
  n.textContent=text;
  return n;
}
function box(tag,cls,...nodes){
  const n=el(tag,"",cls);
  n.append(...nodes);
  return n;
}
function action(text,fn,cls=""){
  const n=el("button",text,cls);
  n.type="button";
  n.onclick=fn;
  return n;
}
document.querySelectorAll(".brand").forEach(n=>n.append($("mark").content.cloneNode(true)));
function icon(i){
  const ns="http://www.w3.org/2000/svg", svg=document.createElementNS(ns,"svg"), p=document.createElementNS(ns,"path");
  svg.setAttribute("viewBox","0 0 24 24");svg.setAttribute("aria-hidden","true");p.setAttribute("d",icons[i]);
  svg.append(p);return svg;
}
const date=t=>new Date(1000*t).toLocaleString("en-US",{month:"short",day:"numeric",hour:"2-digit",minute:"2-digit",second:"2-digit",hour12:false});
const amount=(v,d)=>d==="money_cents"? (v/100).toLocaleString("en-US",{style:"currency",currency:"USD",minimumFractionDigits:v%100?2:0}):v.toLocaleString("en-US");
const unit=d=>d==="money_cents"?"Payments":"Records";
const lane={all:"All work · 24h",open:"Open · 24h",monthly_open:"Open · 30d"};
const badge=(text,cls="")=>el("span",text,"badge "+cls);
const panel=(title,...children)=>box("section","panel",el("h2",title),...children);
function table(columns,rows){
  if(!rows.length)return el("p","No entries in this snapshot.","empty");
  const head=box("tr","",...columns.map(c=>el("th",c)));
  const body=el("tbody");
  for(const row of rows)body.append(box("tr","",...row.map(v=>v instanceof Node?box("td","",v):el("td",String(v)))));
  const wrap=box("div","scroll",box("table","",box("thead","",head),body));
  wrap.tabIndex=0;wrap.setAttribute("role","region");wrap.setAttribute("aria-label",columns.join(", "));
  return wrap;
}
async function api(route,data){
  let response;
  try{
    response=await fetch("/api/"+route,{method:data?"POST":"GET",headers:{Authorization:"Bearer "+token,...(data?{"Content-Type":"application/json"}:{})},
      body:data?JSON.stringify(data):undefined,cache:"no-store",redirect:"error",signal:AbortSignal.timeout(18000)});
  }catch{throw Error("Service unavailable. Refresh to check the outcome before retrying.");}
  if(response.status===401){signout();throw Error("Token rejected or expired. Sign in again.");}
  const result=await response.json();
  if(!response.ok)throw Error(result.error||"Request failed. Refresh this snapshot.");
  return result;
}
async function run(fn){
  if(busy)return;
  busy=true;
  $("error").textContent=$("notice").textContent=$("message").textContent="";
  $("workspace").inert=$("login").inert=true;
  try{await fn();}
  catch(e){
    $(state?"error":"notice").textContent=e.message;
    if(state)$("updated").textContent="Snapshot may be stale";
    else token="";
  }finally{busy=false;$("workspace").inert=$("login").inert=false;}
}
function signout(){
  clearTimeout(expiryTimer);
  token="";state=null;page=0;
  for(const id of ["organization","content","identity","context","metrics","message","error","updated"])$(id).replaceChildren();
  $("login").reset();$("workspace").hidden=true;$("access").hidden=false;$("credential").focus();
}
$("logout").onclick=signout;
$("login").onsubmit=e=>{
  e.preventDefault();token=$("credential").value.trim();$("credential").value="";run(refresh);
};
$("refresh").onclick=()=>run(refresh);
async function refresh(){
  const requested=performance.now();
  const updated=await api("state");
  snapshotTime=requested;
  state=updated;
  $("workspace").hidden=false;$("access").hidden=true;
  $("organization").replaceChildren(el("small","ORGANIZATION"),el("b",state.tenant));
  $("identity").replaceChildren(el("b",state.actor),el("small",state.role));
  $("context").textContent=(state.synthetic?"Synthetic demo":"Operations")+"  /  "+state.tenant+"  /  "+state.role;
  $("updated").textContent="As of "+date(state.now);
  const {requests,elapsed_ms}=state.metrics;
  $("metrics").textContent=requests?requests+" requests · "+Math.round(elapsed_ms/requests)+" ms mean · this worker":"No previous requests";
  render();
}
function mutate(route,data,question,message="Saved to the organization journal."){
  if(confirm(question))run(async()=>{await api(route,data);await refresh();$("message").textContent=message;});
}
function navigate(i){
  page=i;$("message").textContent="";render();$("main").focus();window.scrollTo(0,0);
}
function render(){
  clearTimeout(expiryTimer);
  $("title").textContent=pages[page];
  $("content").replaceChildren();
  document.querySelector("nav").replaceChildren(...pages.map((name,i)=>{
    const item=action(name,()=>navigate(i));
    item.prepend(icon(i));
    if(page===i)item.setAttribute("aria-current","page");
    const count=i===2?state.questions.length:i===3?state.unknown.length:i===5&&state.pending_policy?1:0;
    if(count)item.append(el("span",count,"count"));
    return item;
  }));
  [overview,activity,reviews,reconciliation,offline,policy,audit][page]();
}
const show=(...nodes)=>$("content").append(...nodes);
function balance(r){
  const value=v=>amount(v,r.dimension);
  const pct=r.budget?Math.round(100*r.exposure/r.budget):r.exposure?null:0;
  const bar=el("progress","","fill "+(r.remaining<0?"red":pct>=80?"amber":""));
  bar.max=r.budget||1;bar.value=Math.min(bar.max,r.exposure);
  bar.setAttribute("aria-label",unit(r.dimension)+" "+lane[r.ledger]);
  return box("div","balance",
    box("div","line",el("b",lane[r.ledger]),el("span",value(r.exposure)+" / "+value(r.budget))),
    bar,box("div","line",el("small",value(r.nominal)+" base + "+value(r.surcharge)+" risk allowance"),
      el("small",pct==null?"Over limit":pct+"% used")));
}
function overview(){
  const cards=el("div","","cards");
  for(const r of state.balances.filter(x=>x.ledger==="all")){
    cards.append(box("section","card",el("span",unit(r.dimension)+" available"),el("strong",amount(r.remaining,r.dimension)),
      el("small","Of "+amount(r.budget,r.dimension)+" · rolling 24h")));
  }
  cards.append(box("section","card",el("span","Offline reservations"),el("strong",state.grants.reduce((s,g)=>s+g.keys.length,0)),
      el("small",state.grants.length===1?"1 unsettled batch":state.grants.length+" unsettled batches")));
  show(cards);
  if(state.alerts.length||state.questions.length||state.pending_policy){
    const alerts=box("section","alerts",el("b","Needs attention"));
    for(const a of state.alerts)alerts.append(el("span",a));
    if(state.questions.length)alerts.append(action("Review queue →",()=>navigate(2),"link"));
    if(state.pending_policy)alerts.append(action("View policy proposal →",()=>navigate(5),"link"));
    show(alerts);
  }
  const grid=el("div","","grid");
  for(const d of ["money_cents","records"]){
    grid.append(panel(unit(d)+(d==="money_cents"?" · USD":" · rows"),...state.balances.filter(r=>r.dimension===d).map(balance)));
  }
  show(grid,box("div","line section",el("h2","Latest operations"),action("All activity →",()=>navigate(1),"link")),ops(state.operations.slice(0,5)));
}
function ops(rows){
  return table(["Operation","Status","Gateway","Charge ceiling","Lane","Time"],rows.map(o=>[
    box("details","",el("summary",o.id),el("p",o.ref+" · "+o.group+" · policy v"+o.revision+" · evidence "+o.version+(o.batch?" · batch "+o.batch.slice(0,12):""))),
    badge(o.status,o.status==="confirmed"?"green":o.status==="unknown"?"amber":""),o.actor,
    amount(o.nominal+o.extra,o.dim)+(o.dim==="records"?" rows":""),o.backed?"Backed":"Open",date(o.at)]));
}
function activity(){
  show(el("p","Latest 100 operations by status time. Select an operation to see its business reference and evidence version."),ops(state.operations),
    panel("Recent journal",table(["Sequence","Action","Actor","Revision","Time"],state.events.map(e=>[e.seq,
      (e.denied?"Denied · ":"")+e.action,e.actor,e.revision,date(e.at)]))));
}
function decision(role,yes,no,commit){
  if(role!==state.role)return el("p","Read only. A "+role+" token is required to submit.");
  const id="evidence-"+document.querySelectorAll("input").length;
  const input=el("input");input.id=id;input.maxLength=80;input.required=true;input.pattern="[A-Za-z0-9][A-Za-z0-9_.\\-]{0,79}";
  input.placeholder="e.g. CASE-4031";
  const label=el("label","Independent evidence reference");label.htmlFor=id;
  const send=value=>{if(input.reportValidity())commit(value,input.value);};
  return box("div","decision",label,input,box("div","actions",action(yes,()=>send(true),"primary"),action(no,()=>send(false))));
}
function reviews(){
  show(el("p","Preview the effect on existing charges. Answer using independent evidence, then resubmit the pending operation separately."));
  if(!state.questions.length)show(panel("Review queue",el("p","No pending questions.")));
  for(const q of state.questions){
    show(panel(q.group+" · "+q.operation+(q.batch?" · batch item "+q.position+" of "+q.size:""),
      ...(q.batch?[el("p","This batch is on hold. No items were charged. Review the group, then resubmit the full proposal.")]:[]),
      el("p","Projected group deviation "+amount(q.projected,q.dim)+" · "+unit(q.dim)+" · "+date(q.at)),
      table(["Window","If cleared","If wrong","Limit"],q.preview.clear.map((r,i)=>[lane[r.ledger],amount(r.exposure,q.dim),amount(q.preview.wrong[i].exposure,q.dim),amount(r.budget,q.dim)])),
      decision("reviewer","Mark wrong","Clear group",(wrong,basis)=>mutate("review",{key:q.key,seq:state.seq,wrong,basis,checkpoint:q.checkpoint},(wrong?"Mark wrong":"Clear")+" for "+q.group+"?"))));
  }
}
function reconciliation(){
  show(el("p","Look up the operation at the external provider. Release a charge only with proof that execution is impossible, including late execution."));
  if(!state.unknown.length)show(panel("Unresolved outcomes",el("p","All outcomes are accounted for.")));
  for(const o of state.unknown)show(panel(o.id+" · "+o.ref,ops([o]),decision("reconciler","Confirm execution","Release charge",(occurred,reference)=>
    mutate("reconcile",{operation:o.id,occurred,reference},occurred?"Record confirmed execution?":"Confirm this operation cannot execute later and release the charge?"))));
}
function offline(){
  show(el("p","Every batch reserves its full charge. Expiry stops new local debits. The central reservation stays in place until the gateway settles."),
    panel("Unsettled batches",table(["Gateway","Batch","Operations","Expires","Status"],state.grants.map(g=>[g.owner,g.id.slice(0,12),g.keys.join(", "),date(g.expires),
      g.expires<=state.now?badge("Expired","amber"):badge("Allocated","green")]))),
    panel("Reserved portion of each limit",table(["Resource","Window","Reserved","Total exposure"],state.balances.map(r=>[unit(r.dimension),lane[r.ledger],amount(r.reserved,r.dimension),amount(r.exposure,r.dimension)]))));
}
const ruleNames={
  "money_cents.daily":"Payments · 24h limit","money_cents.monthly_open":"Payments · 30d open limit",
  "money_cents.open_pct":"Payments · open share","records.daily":"Records · 24h limit",
  "records.monthly_open":"Records · 30d open limit","records.open_pct":"Records · open share",
  gamma:"Mispriced groups covered",rho:"Mistaken clearances covered",quota:"Operation quota",
  two_sources_from:"Two-source threshold",review_pct:"Review threshold",questions:"Question limit",lifetime:"Offline lifetime"
};
function ruleText(path,v){
  if(v===undefined)return "Omitted";
  if(typeof v!=="number")return JSON.stringify(v);
  if(path.endsWith("_pct"))return v+"%";
  if(path==="lifetime")return v+" seconds";
  if(path.startsWith("money_cents.")||path==="two_sources_from")return amount(v,"money_cents");
  return v.toLocaleString("en-US");
}
function orderedJSON(value){
  return JSON.stringify(value,(_,v)=>v&&typeof v==="object"&&!Array.isArray(v)
    ?Object.fromEntries(Object.keys(v).sort().map(k=>[k,v[k]])):v,2);
}
function ruleChanges(body){
  const changes=el("div","","rule-changes");
  function change(label,before,after){
    changes.append(box("div","rule-change",el("b",label),
      box("div","",el("small","Current"),el("span",before)),
      box("div","",el("small","Proposed"),el("strong",after))));
  }
  if(body.suspended!=null&&body.suspended!==state.suspended){
    change("Admissions",state.suspended?"Paused":"Admitting",body.suspended?"Paused":"Admitting");
  }
  if(!body.rules)return changes;
  const before=state.rules, after=body.rules;
  const keys=(a,b)=>[...new Set([...Object.keys(a),...Object.keys(b)])].sort();
  for(const key of keys(before,after)){
    if(key==="catalog")continue;
    const paths=["money_cents","records"].includes(key)?keys(before[key]||{},after[key]||{}):[null];
    for(const k of paths){
      const path=k?key+"."+k:key, a=k?before[key]?.[k]:before[key], b=k?after[key]?.[k]:after[key];
      if(orderedJSON(a)!==orderedJSON(b))change(ruleNames[path]||path,ruleText(path,a),ruleText(path,b));
    }
  }
  const index=rules=>new Map(rules.catalog.map(r=>[r.intent.kind+" / "+r.intent.reference,r]));
  const left=index(before), right=index(after);
  const affected=[...new Set([...left.keys(),...right.keys()])].sort().filter(
    k=>orderedJSON(left.get(k))!==orderedJSON(right.get(k)));
  if(affected.length){
    const diff=box("details","catalog-diff",el("summary","Affected catalog entries ("+affected.length+")"));
    // Materialize large policy records only when opened. Render every value as text.
    for(const key of affected){
      const status=left.has(key)?right.has(key)?"Changed":"Removed":"Added";
      const fields=status==="Changed"?keys(left.get(key),right.get(key))
        .filter(k=>orderedJSON(left.get(key)[k])!==orderedJSON(right.get(key)[k])):[];
      const record=box("details","catalog-record",el("summary",status+" · "+key+(fields.length?" · "+fields.join(", "):"")));
      record.ontoggle=()=>{
        if(!record.open||record.children.length>1)return;
        const side=(name,entry)=>box("div","",el("b",name),el("pre",entry?orderedJSON(entry):"No entry"));
        record.append(box("div","record-pair",side("Current",left.get(key)),side("Proposed",right.get(key))));
      };
      diff.append(record);
    }
    changes.append(diff);
  }
  if(!changes.childElementCount)changes.append(el("p","No rule values changed. A replacement still resets pending reviews and clears discounts."));
  return changes;
}
function policyImpact(data,body){
  const rows=data.after.map((r,i)=>{
    const before=data.before[i], f=n=>amount(n,r.dimension);
    return [unit(r.dimension)+" / "+lane[r.ledger],f(before.remaining),f(r.remaining),
            badge(r.remaining<0?"Over limit":"Within limit",r.remaining<0?"amber":"green")];
  });
  const c=data.catalog;
  const result=box("div","policy-impact",el("h3","Proposed changes"),ruleChanges(body),
    el("h3","Projected availability"),el("p","Journal entry "+data.sequence+" · "+data.reviews_reset+
      " pending reviews reset · "+c.added+" records added · "+c.changed+" changed · "+c.removed+" removed"),
    table(["Budget","Now","Proposed","Result"],rows));
  if(data.after.some(r=>r.remaining<0))result.append(el("p","At least one new limit is below existing exposure. Changing a limit cannot recall outstanding grants.","risk"));
  return result;
}
function pendingPolicy(pending){
  const own=state.actor===pending.proposer;
  const left=(pending.expires-state.now)*1000-(performance.now()-snapshotTime);
  const expired=left<=0;
  const heading=own?"Your proposal":"Review a proposal";
  const status=badge(expired?"Expired":pending.can_approve?"Ready for review":own?"Awaiting review":"Approval blocked","amber");
  const reason=pending.reason?pending.reason[0].toUpperCase()+pending.reason.slice(1)+".":"";
  const note=el("p",expired?"This proposal expired. Decline, withdraw or submit a new proposal.":reason||
    (own?"Another administrator must approve this change.":"Check the proposed values and balances before approving."));
  note.setAttribute("role","status");
  function decide(approve){
    const verb=approve?"Approve":own?"Withdraw":"Decline";
    mutate("policy/decision",{proposal:pending.id,checkpoint:pending.checkpoint,approve},
      verb+" the proposal from "+pending.proposer+" for policy v"+pending.revision+"?"+
      (approve?" This will apply the reviewed change immediately.":" The active policy will stay unchanged."),
      approve?"Proposal approved and applied.":own?"Proposal withdrawn.":"Proposal declined.");
  }
  const buttons=box("div","actions",action(own?"Withdraw proposal":"Decline proposal",()=>decide(false)));
  if(pending.can_approve&&!own&&!expired){
    const approve=action("Approve and apply",()=>decide(true),"primary");
    buttons.prepend(approve);
    expiryTimer=setTimeout(()=>{
      approve.disabled=true;
      status.textContent="Expired";
      note.textContent="This proposal expired. Refresh to review the latest state.";
    },left);
  }
  const review=panel(heading,box("div","line",el("b","Submitted by "+pending.proposer),status),
    box("div","proposal-meta",el("span","Based on v"+pending.revision),
      el("span","Expires "+date(pending.expires)+" local time"),el("span","ID "+pending.id)),
    policyImpact(pending.preview,pending),note,buttons);
  review.classList.add("proposal");
  return review;
}
function policy(){
  const dual=state.dual_control, pending=state.pending_policy;
  const p=panel("Policy v"+state.revision,badge(state.suspended?"Paused":"Admitting",state.suspended?"amber":"green"),
    el("p","Pausing blocks new online work and allocations. Disconnected gateways can still spend previously reserved rights until expiry."));
  show(p);
  if(!state.rules){p.append(el("p","An administrator token is required to edit rules."));return;}
  if(dual)p.append(el("p","One administrator can pause immediately. A second administrator must approve new rules or a return to service.","approval-note"));
  if(!state.suspended||!dual){
    const pause=pending?"Pause admissions immediately and cancel the pending proposal?":"Pause admissions immediately?";
    p.append(action(state.suspended?"Resume admissions":"Pause admissions",()=>mutate("policy",
      {revision:state.revision,suspended:!state.suspended},state.suspended?"Resume admissions?":pause)));
  }
  if(pending&&dual){
    show(pendingPolicy(pending));
    if((pending.expires-state.now)*1000>performance.now()-snapshotTime)return;
  }
  const editor=el("textarea");editor.value=JSON.stringify(state.rules,null,2);editor.spellcheck=false;editor.setAttribute("aria-label","Policy JSON");
  const result=el("div","","policy-response"), resume=el("div","","policy-response");
  for(const region of [result,resume])region.setAttribute("aria-live","polite");
  function clear(){result.replaceChildren();resume.replaceChildren();}
  editor.oninput=clear;
  function preview(resuming){
    run(async()=>{
      clear();
      const body={revision:state.revision};
      if(resuming)body.suspended=false;
      else{
        try{body.rules=JSON.parse(editor.value);}catch{throw Error("Check policy JSON syntax.");}
        if(!body.rules||typeof body.rules!=="object"||Array.isArray(body.rules))throw Error("Enter a rules object.");
      }
      const data=await api("policy/preview",body);
      const changes={...body,checkpoint:data.checkpoint};
      const destination=resuming?resume:result;
      destination.append(policyImpact(data,data.effective_rules?{...body,rules:data.effective_rules}:body),
        el("p","Any intervening journal update requires a new preview."),
        dual?action("Submit for approval",()=>mutate("policy/propose",changes,
          resuming?"Ask another administrator to resume admissions?":"Submit these rules for independent approval?",
          "Proposal saved. A different administrator must approve it before it takes effect."),"primary")
        :action("Publish revision",()=>mutate("policy",changes,
          "Replace the current rules and invalidate previous clearances?"),"primary"));
    });
  }
  if(state.suspended&&dual)p.append(action("Preview resuming admissions",()=>preview(true)),resume);
  show(panel("Edit rules",el("p","Publishing resets pending reviews and removes clearance discounts. Previously identified errors remain charged."+
    (state.suspended?" A rule change leaves admissions paused.":"")),
    editor,action("Preview impact",()=>preview(false),"primary"),result));
}
function audit(){
  const p=panel("Journal checkpoint",el("p","Sequence "+state.seq),el("code",state.head),el("p","Retain this journal head independently. The pseudonymous report has a separate export head for the offline verifier."));
  show(p);
  if(state.role!=="auditor"){p.append(el("p","An auditor token is required to export."));return;}
  const result=el("div");
  p.append(action("Download report",()=>run(async()=>{
    const report=await api("export"), snapshot=report.entries.at(-1).event;
    if(snapshot.source_head!==state.head)throw Error("Journal changed. Refresh before exporting.");
    const a=el("a");a.href=URL.createObjectURL(new Blob([JSON.stringify(report)],{type:"application/json"}));
    a.download="boundtally-"+state.seq+".json";a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000);
    result.replaceChildren(el("p","Save the export head through a separate trusted channel."),el("code",report.head));
  }),"primary"),result);
}
