const $ = id => document.getElementById(id)
function add(parent,tag,text,cls=""){
  const el=document.createElement(tag)
  el.className=cls
  el.textContent=text
  parent.append(el)
  return el
}
function route(){
  const hash=["#overview","#pilot","#lab","#check","#results","#install"].includes(location.hash)?location.hash:"#overview"
  $("menu").setAttribute("aria-expanded","false")
  document.querySelector("nav").classList.remove("open")
  $("engine").hidden=!["#check","#lab","#results"].includes(hash)
  document.title=({overview:"Loss limits for AI agents",pilot:"Pilot planner",lab:"Simulator",results:"Research",install:"Install",check:"Verify report"})[hash.slice(1)]+" | BoundTally"
  document.querySelectorAll("section").forEach(s=>s.hidden="#"+s.id!==hash)
  document.querySelectorAll("nav a").forEach(a=>{a.classList.toggle("active",a.hash===hash);if(a.hash===hash)a.setAttribute("aria-current","page");else a.removeAttribute("aria-current")})
  if(hash==="#lab"||hash==="#check")startLab()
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
}).catch(()=>loadFailure("Saved run unavailable. Run a fresh simulation."))
}
function loadFailure(message){
  $("status").textContent=message
  $("retry").hidden=false
}
function restart(){
  clearTimeout(timer)
  if(worker)worker.terminate()
  busy(true)
  $("run").textContent="Loading engine…"
  $("status").textContent=""
  $("retry").hidden=true
  try{
    worker=new Worker("worker.js",{type:"module"})
    worker.onerror=unavailable
    worker.onmessage=receive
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
  busy(true)
  $("run").textContent="Engine unavailable"
  if(current==="check")$("answer").textContent="Check interrupted. Retry loading."
  loadFailure("Browser engine unavailable. Check the local server and retry.")
}
$("retry").onclick=()=>location.reload()

function busy(b){
  for(const id of ["attack","wrong","forged","defence","file","head"])$(id).disabled=b && Boolean(current)
  $("verify").disabled=$("run").disabled=b
  $("run").textContent=b?"Working…":"Run 100 deals →"
}
function receive({data}){
  clearTimeout(timer)
  if(data.fatal){unavailable();return}
  busy(false)
  if(data.error){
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
  try{worker.postMessage({file:await file.text(),head:$("head").value.trim()})}
  catch{clearTimeout(timer);$("answer").textContent="Cannot read file.";busy(false)}
}
let labStarted=false, studiesStarted=false
function startLab(){
  if(labStarted)return
  labStarted=true
  loadSaved()
  restart()
}
function startStudies(){
  if(studiesStarted)return
  studiesStarted=true
fetchJSON("banking.json").then(data=>{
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
}).catch(()=>loadFailure("Banking results unavailable."))
fetchJSON("bench.json").then(data=>{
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
}).catch(()=>loadFailure("Benchmark data unavailable."))

fetchJSON("model.json").then(data=>{
  $("modelnote").textContent=data.note
  const table=add($("modeltable"),"table","")
  for(const [i,row] of data.rows.entries()){
    const tr=add(table,"tr","")
    for(const value of row)add(tr,i===0?"th":"td",value.trim().replaceAll("AgentShield","BoundTally"))
  }
}).catch(()=>loadFailure("Model results unavailable."))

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
route()
