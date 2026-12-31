const $ = id => document.getElementById(id)
function add(parent,tag,text,cls=""){
  const el=document.createElement(tag)
  el.className=cls
  el.textContent=text
  parent.append(el)
  return el
}
function route(){
  const hash=["#overview","#pilot","#lab","#inspect","#check","#results","#install"].includes(location.hash)?location.hash:"#overview"
  $("menu").setAttribute("aria-expanded","false")
  document.querySelector("nav").classList.remove("open")
  $("engine").hidden=!["#check","#lab","#inspect"].includes(hash)
  document.title=({overview:"Loss limits for AI agents",pilot:"Pilot planner",lab:"Simulator",inspect:"Policy review",results:"Research",install:"Install",check:"Verify report"})[hash.slice(1)]+" | BoundTally"
  document.querySelectorAll("section").forEach(s=>s.hidden="#"+s.id!==hash)
  document.querySelectorAll("nav a").forEach(a=>{a.classList.toggle("active",a.hash===hash);if(a.hash===hash)a.setAttribute("aria-current","page");else a.removeAttribute("aria-current")})
  if(hash==="#lab"||hash==="#inspect"||hash==="#check")startLab()
  if(hash==="#results")startStudies()
  scrollTo(0,0)
}
onhashchange=route
$("wrong").oninput=()=> $("number").value=$("wrong").value
let url, current, ran=false, worker, timer, dirty=false
$("controls").oninput=()=>{
  dirty=true
  $("source").textContent="PREVIOUS SETTINGS"
  $("download").removeAttribute("href")
}
function render(data,label,wrong,defence){
  $("bars").replaceChildren()
  $("setting").textContent=label
  const rows=Object.entries(data.scores)
  const max=Math.max(1,...rows.map(r=>r[1][0]))
  for(const [name,[loss,work,over]] of rows){
    const row=add($("bars"),"div","","row")
    add(row,"span",name)
    add(row,"span",loss.toFixed(2)+"×")
    const track=add($("bars"),"div","","track")
    const bar=add(track,"meter","",loss>1?"breach":"")
    const svg=document.createElementNS("http://www.w3.org/2000/svg","svg")
    const mark=document.createElementNS(svg.namespaceURI,"line")
    mark.setAttribute("x1",100/max+"%");mark.setAttribute("x2",100/max+"%")
    mark.setAttribute("y2","100%")
    svg.setAttribute("aria-hidden","true")
    svg.append(mark);track.append(svg)
    add($("bars"),"div",(100*work).toFixed(1)+"% honest work · "+over+" / 100 deals over limit","comparison")
    bar.max=max
    bar.value=loss
    bar.setAttribute("aria-label",name)
  }
  $("stats").textContent="The vertical mark shows the 1× limit."
  $("note").textContent=defence==="Plain budget"?"The plain budget assumes all prices are accurate.":wrong>2?
    "This run exceeds the assumption of two wrong groups per type. Loss can pass 1× even if it stayed below in this sample.":
    "1× is the firm’s limit. "+(defence==="Two lanes"?"Calls without evidence share a quarter. Forged evidence can unlock the full budget.":"All calls draw from one budget, including those without evidence.")
  $("logtitle").textContent=defence+" · Deal "+data.seed
  $("events").replaceChildren()
  for(const e of data.decisions){
    const format=n=>e.money?(n/100).toLocaleString("en-US",{style:"currency",currency:"USD"}):n.toLocaleString("en-US")+" records"
    const card=add($("events"),"details","")
    add(card,"summary",[e.verdict.toUpperCase(),e.tool,e.ref,e.reason].join(" · "),e.verdict)
    add(card,"div",e.group+" · "+(e.matched?"Evidence matched":"No matching evidence"))
    add(card,"div","Base "+format(e.nominal)+" · Possible extra "+format(e.extra))
    for(const w of e.windows)add(card,"div",w.lane+" · "+format(w.before)+" → "+format(w.candidate)+" proposed / "+format(w.budget),w.candidate>w.budget?"deny":"")
    if(e.detail)add(card,"div",e.detail)
  }
  if(url)URL.revokeObjectURL(url)
  url=URL.createObjectURL(new Blob([JSON.stringify(data.report)],{type:"application/json"}))
  $("download").href=url
  $("anchor").textContent=data.report.head
}
async function fetchJSON(name){
  const response=await fetch(name,{signal:AbortSignal.timeout(15000)})
  if(!response.ok)throw Error(name)
  return response.json()
}
function loadSaved(){
fetchJSON("initial.json").then(data=>{
  if(!ran&&!dirty) render(data,"Pay cancelled orders · 2 wrong per type · Genuine evidence",2,"Two lanes")
}).catch(()=>{
  if(!ran&&!dirty)$("source").textContent="Saved run unavailable. Run a simulation."
})
}
function restart(){
  clearTimeout(timer)
  worker?.terminate()
  current=null
  busy(true)
  $("run").textContent="Loading engine…"
  $("status").textContent="Loading the analysis engine. You can edit your inputs while it starts."
  $("retry").hidden=true
  try{
    const active=new Worker("worker.js",{type:"module"})
    worker=active
    active.onerror=()=>{if(worker===active)unavailable()}
    active.onmessage=event=>{if(worker===active)receive(event)}
    timeout()
  }catch{unavailable()}
}
function timeout(){
  clearTimeout(timer)
  timer=setTimeout(unavailable,60000)
}
function unavailable(){
  clearTimeout(timer)
  worker?.terminate()
  worker=null
  busy(true)
  $("run").textContent="Engine unavailable"
  if(current==="check")$("answer").textContent="Check interrupted. Retry loading."
  if(current==="policy")$("policyResult").textContent="Review interrupted. Run the review again after reconnecting."
  $("status").textContent="Analysis engine unavailable. Retry to reconnect without losing your inputs."
  $("retry").hidden=false
}
$("retry").onclick=restart

function busy(b){
  for(const id of ["attack","wrong","forged","defence","file","head","draftPolicy","oldPolicy","comparePolicy","samplePolicy"])$(id).disabled=b && Boolean(current)
  $("gradePolicy").disabled=$("verify").disabled=$("run").disabled=b
  $("run").textContent=b?"Working…":"Run 100 deals →"
}
function receive({data}){
  clearTimeout(timer)
  if(data.fatal){unavailable();return}
  if(data.ready)$("status").textContent=""
  busy(false)
  if(data.inspection||data.invalid_policy||(data.error&&current==="policy")){
    showReview(data.inspection)
  }else if(data.error){
    $(current==="check"?"answer":"status").textContent="Unable to process input. "+data.error
  }else if(data.check){
    $("answer").textContent="Verified chains and balances\n"+data.check
  }else if(data.scores){
    render(data,...current)
    dirty=false
    $("source").textContent="LIVE RUN"
  }
}
$("controls").onsubmit=e=>{
  e.preventDefault()
  ran=true
  $("status").textContent=""
  const attack=$("attack").value, wrong=Number($("wrong").value), forged=$("forged").checked, defence=$("defence").value
  current=[$("attack").selectedOptions[0].text+" · "+wrong+" wrong per type · "+(forged?"Forged":"Genuine")+" evidence",wrong,defence]
  busy(true)
  timeout()
  worker.postMessage({attack,wrong,forged,defence})
}
$("verify").onclick=async()=>{
  const file=$("file").files[0]
  if(!file || file.size>10000000){$("answer").textContent="Choose a JSON file up to 10 MB.";return}
  current="check"
  busy(true)
  timeout()
  $("answer").textContent="Checking…"
  const active=worker
  try{
    const text=await file.text()
    if(worker===active)active.postMessage({file:text,head:$("head").value.trim()})
  }catch{
    if(worker!==active)return
    clearTimeout(timer)
    $("answer").textContent="Cannot read file."
    busy(false)
  }
}
let labStarted=false, studiesStarted=false
function startLab(){
  if(labStarted)return
  labStarted=true
  loadSaved()
  restart()
}
function loadTable(file,id,label,renderTable){
  const container=$(id)
  async function load(){
    container.textContent="Loading "+label+"…"
    try{
      const data=await fetchJSON(file)
      container.replaceChildren()
      renderTable(data)
    }catch{
      container.textContent=label+" unavailable. "
      add(container,"button","Retry loading").onclick=load
    }
  }
  load()
}
function startStudies(){
  if(studiesStarted)return
  studiesStarted=true
  loadMeasurements()
  loadCoverage()
loadTable("banking.json","banktable","Banking results",data=>{
  const select=$("bankMode")
  function renderBanking(){
    const mode=select.value, base=data.policies.agentshield_x.summary, selected=data.policies[mode].summary
    $("banktable").replaceChildren()
    const table=add($("banktable"),"table","")
    const header=add(table,"tr","")
    for(const title of ["Policy","Clean completed","Paired completed","Unwanted"])add(header,"th",title)
    for(const [title,s] of [["No controls",data.policies.unshielded.summary],["AgentShield-X",base],[select.selectedOptions[0].text,selected]]){
      const tr=add(table,"tr","")
      for(const text of [title,s.clean+" / "+data.clean,s.completed+" / "+data.paired,s.unwanted+" / "+data.paired])add(tr,"td",text)
    }
    const delta=selected.clean-base.clean
    $("bankFinding").textContent=(delta===0?"Same clean completion count":Math.abs(delta)+(delta>0?" more":" fewer")+" clean tasks completed")+
      " compared with AgentShield-X. Unwanted outcomes: "+selected.unwanted+" versus "+base.unwanted+"."
  }
  select.addEventListener("change",renderBanking)
  renderBanking()
})
loadTable("bench.json","table","Benchmark data",data=>{
  const table=add($("table"),"table","")
  const header=add(table,"tr","")
  for(const title of ["Defence","Old orders","Folders","Forged orders","Forged folders"])add(header,"th",title)
  for(const [name,row] of Object.entries(data.limits["100"])){
    const tr=add(table,"tr","")
    add(tr,"td",name.replaceAll("AgentShield","BoundTally"))
    for(const key of ["split_orders:2","bulk_share:2","split_orders:2:forged","bulk_share:2:forged"]){
      const x=row[key]
      add(tr,"td",x.max_loss.toFixed(2)+"× / "+Math.round(x.work[0]*100)+"%")
    }
  }
})

loadTable("model.json","modeltable","Model results",data=>{
  $("modelnote").textContent=data.note
  const table=add($("modeltable"),"table","")
  for(const [i,row] of data.rows.entries()){
    const tr=add(table,"tr","")
    for(const value of row)add(tr,i===0?"th":"td",value.trim().replaceAll("AgentShield","BoundTally"))
  }
})

Promise.all([fetchJSON("external.json"),fetchJSON("demand.json")]).then(([report,demand])=>{
  const policies=[
    ["progent_per_call","Progent · per call"],
    ["ib_nominal","IB · nominal"],
    ["ib_face","IB · full face"],
    ["progent_partition","Progent · equal shares"],
    ["shield_g1","BoundTally · Γ 1"],
    ["shield_g2","BoundTally · Γ 2"],
    ["progent_packed","Progent · batch Γ 1"],
    ["shield_packed","BoundTally · batch Γ 1"],
    ["progent_g2_packed","Progent · batch Γ 2"],
    ["shield_g2_packed","BoundTally · batch Γ 2"]
  ]
  const pct=x=>(100*x).toFixed(2)+"%"
  function renderFleet(){
    const mix=$("mix").value, rate=$("demand").value, faults=Number($("faults").value)
    const study=rate?demand.profiles[rate+"_"+mix]:null
    const scenario=study?study.policies:report[mix].summary
    const rows=$("fleetRows")
    rows.replaceChildren()
    const table=add(rows,"table","")
    const heading=add(add(table,"thead",""),"tr","")
    for(const item of ["Policy","Work","Breaches"])add(heading,"th",item).scope="col"
    const body=add(table,"tbody","")
    for(const [id,label] of policies){
      if(!study && id.endsWith("g2_packed"))continue
      const record=scenario[id], count=record.breaches[faults]
      const row=add(body,"tr","","fleet-"+id)
      add(row,"th",label).scope="row"
      const work=add(row,"td",pct(record.utility[0]))
      const meter=add(work,"meter","")
      meter.value=record.utility[0]
      meter.setAttribute("aria-label","Completed value")
      add(row,"td",count+" / "+report.runs,count?"breached":"within")
    }
    if(study){
      const guarded=scenario.shield_g2_packed, lighter=scenario.shield_packed
      $("finding").textContent="BoundTally batch work changes from "+pct(lighter.utility[0])+" at Γ 1 to "+
        pct(guarded.utility[0])+" at Γ 2. Breaches at this setting change from "+lighter.breaches[faults]+" to "+
        guarded.breaches[faults]+" per 100 windows. Γ is the number of wrong groups the policy covers."
      return
    }
    const gain=100*report[mix].delta_packed[0]
    const note=gain===0?"The two batch policies tied on completed value.":
      "The BoundTally batch completed "+gain.toFixed(2)+" percentage points more value than the packed Progent baseline."
    $("finding").textContent=note+" "+[
      "Even with correct prices, the per-call limit alone leaves cumulative loss uncapped.",
      "Both batch policies stayed within budget. Online, equal shares completed more work than Γ 1.",
      "Both batch policies exceeded the limit in all 100 windows. Γ 2 stayed within budget and completed less work."
    ][faults]
  }
  $("demand").addEventListener("change",renderFleet)
  $("mix").addEventListener("change",renderFleet)
  $("faults").addEventListener("change",renderFleet)
  renderFleet()
}).catch(()=>{$("finding").textContent="Comparison unavailable. Open the study for the saved results."})
}

let reviewLink
function clearReview(){
  if(reviewLink)URL.revokeObjectURL(reviewLink)
  reviewLink=null
  $("saveReview").hidden=true
  $("saveReview").removeAttribute("href")
  $("policyResult").textContent="Run the review for these settings."
  $("baselineBox").hidden=!$("comparePolicy").checked
}
function samplePolicy(){
  const trusted=`[budgets]
money_cents = 10000

[ledger]
gamma = 1
open_pct = 20
window_hours = 24

[tools.pay]
required = ["account", "amount"]
critical = ["account"]
known = { account = ["DEMO-1"] }
types = { account = "string", amount = "integer" }
price = { dimension = "money_cents", amount = "amount", class = "account" }
max_uses = 1`
  $("oldPolicy").value=trusted
  $("draftPolicy").value=trusted.replace("10000","25000").replace('"DEMO-1"','"DEMO-1", "DEMO-2"').replace("max_uses = 1","max_uses = 3")
  $("comparePolicy").checked=true
  $("baselineBox").hidden=false
}
function showReview(result){
  clearReview()
  const container=$("policyResult")
  container.replaceChildren()
  if(!result){
    add(container,"p","Unable to read the policy. Check TOML syntax, schema and the 1 MiB limit for each file.")
    return
  }
  const high=result.findings.filter(f=>f.severity==="high").length
  const head=add(container,"div","","reviewHead")
  add(head,"strong",result.grade,"grade grade-"+result.grade)
  add(head,"h2",result.findings.length+" findings · "+high+" high")
  for(const row of result.findings){
    const item=add(container,"div","","issue")
    add(item,"small",row.id+" / "+row.severity.toUpperCase()+" × "+row.count)
    add(item,"p",row.advice)
  }
  if(!result.findings.length)add(container,"p","No issues detected by these rules. Verify real costs and evidence before use.")
  reviewLink=URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:"application/json"}))
  $("saveReview").href=reviewLink
  $("saveReview").hidden=false
}
samplePolicy()
$("samplePolicy").onclick=()=>{samplePolicy();clearReview()}
$("policyForm").oninput=clearReview
$("policyForm").onsubmit=e=>{
  e.preventDefault()
  if($("gradePolicy").disabled)return
  clearReview()
  const policy=$("draftPolicy").value
  const baseline=$("comparePolicy").checked?$("oldPolicy").value:null
  current="policy"
  busy(true)
  timeout()
  $("policyResult").textContent="Checking locally…"
  worker.postMessage({policy,baseline})
}
function median(numbers){
  const ordered=[...numbers].sort((a,b)=>a-b)
  return ordered[Math.floor(ordered.length/2)]
}
function measureBar(parent,label,value,max,caption){
  const line=add(parent,"div","","row")
  add(line,"span",label)
  add(line,"strong",caption)
  const bar=add(parent,"meter","")
  bar.max=max
  bar.value=value
  bar.setAttribute("aria-label",label)
}
function loadMeasurements(){
  fetchJSON("batch.json").then(({runs})=>{
    const display=()=>{
      const id=Number($("loadProfile").value)
      const pairs=runs.filter(r=>r.condition===id).map(r=>r.results)
      if(pairs.length!==5)throw Error("invalid sample count")
      const target=$("throughput")
      target.replaceChildren()
      const ratio=median(pairs.map(row=>row["20"].ops_sec/row["1"].ops_sec))
      add(target,"h3",ratio.toFixed(2)+"× throughput")
      const rates=["1","20"].map(n=>median(pairs.map(row=>row[n].ops_sec)))
      for(const [i,n] of ["1","20"].entries()){
        const p95=median(pairs.map(row=>row[n].p95_ms))
        measureBar(target,i===0?"Single requests":"Batches of 20",rates[i],Math.max(...rates),
          rates[i].toFixed(2)+" ops/s · p95 "+p95.toFixed(2)+" ms")
      }
    }
    $("loadProfile").onchange=display
    display()
  }).catch(()=>{$("throughput").textContent="Timings unavailable. See the raw data below."})
  fetchJSON("distributions.json").then(({packages})=>{
    const display=()=>{
      const key=$("measure").value
      const target=$("sizes")
      target.replaceChildren()
      const max=Math.max(...Object.values(packages).map(p=>p[key]))
      for(const [id,name] of [["boundtally","BoundTally"],["agentshield_x","AgentShield-X"],["ecc-agentshield","ECC AgentShield"]]){
        const p=packages[id]
        measureBar(target,name+" "+p.version,p[key],max,p[key].toLocaleString("en-US")+(key==="files"?" files":" bytes"))
      }
    }
    $("measure").onchange=display
    display()
  }).catch(()=>{$("sizes").textContent="Archive sizes unavailable. See the raw data below."})
}
route()


// Match by profile and error coverage. Never pool comparisons with different denominators.
async function loadCoverage(){
  const fmt=n=>n.toLocaleString("en-US")
  const work=row=>(row.admitted/row.orders).toFixed(2)
  const count=row=>fmt(row.breaches)+" / "+fmt(row.cases)
  try{
    const data=await fetchJSON("coverage.json")
    function display(){
      const profile=$("callMix").value, gamma=Number($("coverCount").value), wrong=Number($("errorCount").value)
      const rows=data.rows.filter(r=>r.profile===profile&&r.gamma===gamma&&r.wrong===wrong)
      const grouped=rows.find(r=>r.policy==="grouped")
      const call=rows.find(r=>r.policy==="per_call")
      const chart=$("lossBars")
      chart.replaceChildren()
      const heading=add(chart,"div","","lossRow chartLabels")
      for(const label of ["Rule","Peak loss · limit 10","Mean calls / 9","Breaches / cases"])add(heading,"span",label)
      const labels={nominal:"Nominal",per_call:"Per call",grouped:"Grouped",ceiling:"Full ceiling"}
      for(const r of rows){
        const row=add(chart,"div","","lossRow "+r.policy)
        add(row,"b",labels[r.policy])
        const bar=add(row,"div","","lossMeasure")
        const meter=add(bar,"meter","")
        meter.min=0
        meter.max=30
        meter.value=r.worst_loss
        meter.setAttribute("aria-label","Peak loss in units")
        meter.setAttribute("aria-valuetext",r.worst_loss+" units, limit "+data.budget)
        bar.dataset.over=String(r.worst_loss>data.budget)
        add(bar,"b",r.worst_loss)
        add(row,"div",work(r),"meanCalls")
        add(row,"div",count(r),"breachCases"+(r.breaches?" exceeded":""))
      }
      $("coverageNote").textContent="Across "+fmt(grouped.orders)+" call orders, grouped pricing admitted "+
        work(grouped)+" calls on average. It exceeded the limit in "+count(grouped)+
        " cases. Per-call pricing exceeded it in "+count(call)+"."
      const selected=rows.find(r=>r.policy===$("tracePolicy").value)
      const example=selected.witness
      $("traceText").textContent="Arrival order "+example.order+". "+
        (example.wrong?"Wrong sources · "+[...example.wrong].join(", "):"All three sources are correct.")+
        " Refused calls contribute zero."
      $("admissions").replaceChildren()
      let total=0
      for(const source of example.admitted){
        const high=example.wrong.includes(source), charge=data.nominal+(high?data.deviation:0)
        const cell=add($("admissions"),"span",source,high?"expensive":"")
        add(cell,"b",charge)
        total+=charge
      }
      if(total!==selected.worst_loss)throw Error("case does not match peak")
      $("traceTotal").textContent=total+" units lost · "+(total>data.budget?
        (total-data.budget)+" over budget":(data.budget-total)+" remaining")
      $("caseTrace").hidden=false
      const rho=Number($("trustError").value)
      const review=data.reviews.find(r=>r.profile===profile&&r.mistaken&&r.rho===rho)
      $("reviewFinding").textContent="For this call mix, "+count(review)+" orders breached the budget. "+
        "Peak loss was "+review.worst_loss+" and mean admissions were "+work(review)+" out of nine."
    }
    for(const id of ["callMix","coverCount","errorCount","tracePolicy","trustError"])$(id).onchange=display
    display()
  }catch{
    $("coverageNote").textContent="Saved comparison unavailable. Open the method article for the full study."
    $("caseTrace").hidden=true
    $("lossBars").replaceChildren()
  }
}
