// The overview and planner require no network requests, analytics or Python runtime.
;(()=>{
  const get=id=>document.getElementById(id)
  const nav=document.querySelector("nav")
  const menu=get("menu")
  function closeMenu(){
    nav.classList.remove("open")
    menu.setAttribute("aria-expanded","false")
  }
  menu.onclick=()=>{
    const open=nav.classList.toggle("open")
    menu.setAttribute("aria-expanded",String(open))
    if(open)nav.querySelector("a").focus()
  }

  nav.onclick=closeMenu
  document.addEventListener("keydown",event=>{
    if(event.key==="Escape"&&nav.classList.contains("open")){closeMenu(); menu.focus()}
  })
  const format=(amount,money=true)=>money?"$"+amount.toLocaleString("en-US"):amount.toLocaleString("en-US")+" records"
  const point=(n,r)=>[200-Math.cos(n*Math.PI)*r,183-Math.sin(n*Math.PI)*r]
  for(let i=0;i<=80;++i){
    const dash=document.createElementNS("http://www.w3.org/2000/svg","path")
    dash.setAttribute("d","M"+point(i/80,177)+"L"+point(i/80,i%8===0?189:182))
    get("ticks").append(dash)
  }
  function project(){
    const amount=Number(get("offer").value), total=6200+amount
    const denied=total>10000
    get("ticket").textContent=format(amount)
    get("projected").textContent=format(total)
    get("signal").textContent=denied?"× Refuse":"✓ Allow"
    get("reason").textContent=denied?format(total-10000)+" over limit":format(10000-total)+" would remain"
    document.querySelector(".instrument").classList.toggle("blocked",denied)
    const [x,y]=point(Math.min(1,total/10000),164)
    get("needle").setAttribute("cx",x)
    get("needle").setAttribute("cy",y)
    get("proposedArc").setAttribute("stroke-dasharray",Math.min(37,amount/100-1)+" 100")
  }
  get("offer").oninput=project
  project()
  let brief=""
  function plan(){
    const payments=get("case").value==="payments"
    const cap=get("cap").valueAsNumber, share=Number(get("portion").value)
    const groups=Number(get("groups").value)
    const title=get("case").selectedOptions[0].text
    get("briefTitle").textContent=title
    get("groupValue").textContent=groups
    get("portionValue").textContent=share+"%"
    get("capLabel").textContent=payments?"Daily loss limit (USD)":"Daily limit (records)"
    const shares=get("shares"), list=get("checks")
    shares.replaceChildren()
    list.replaceChildren()
    get("split").replaceChildren()
    brief=""
    if(!get("cap").validity.valid||!Number.isSafeInteger(cap)){
      get("allocation").textContent="Enter a whole number from 1 to 100,000,000."
      return
    }
    const offline=Math.floor(cap*share/100)
    const meter=document.createElement("meter")
    meter.max=cap
    meter.value=cap-offline
    get("split").append(meter)
    const lines=["Online "+format(cap-offline,payments),"Offline "+format(offline,payments)]
    for(const line of lines){
      const label=document.createElement("span")
      label.textContent=line
      shares.append(label)
    }
    const note=offline?"The offline amount is reserved from the same daily limit. Actual grants must also fit the open and monthly limits.":"Stop dispatch during an outage. No offline grants are planned."
    get("allocation").textContent=note
    const checks=[
      "Replay a fixed synthetic workload and measure completion, refusals and review time.",
      "Keep total exposure within "+format(cap,payments)+" with up to "+groups+" mispriced groups. Test the next group separately to find the boundary.",
      offline?"Disconnect the controller. Reject expired or unmatched work, then reconcile once.":"Disconnect the controller and confirm that new work stops.",
      "Verify the final report against an independently retained head before expanding the pilot."
    ]
    for(const line of checks){
      const item=document.createElement("li")
      item.textContent=line
      list.append(item)
    }
    brief=["BoundTally | Synthetic evaluation plan",title,"Daily cap "+format(cap,payments),...lines,note,"",...checks.map((v,i)=>i+1+". "+v),"","Assign an engineering owner and an independent reviewer. No live dispatch in this evaluation.","https://github.com/Rameshwor34/BoundTally/blob/main/docs/PILOT.md"].join("\n")
  }
  get("planner").oninput=plan
  get("planner").onsubmit=e=>{
    e.preventDefault()
    plan()
    if(!brief)return
    const link=document.createElement("a")
    link.href=URL.createObjectURL(new Blob([brief+"\n"],{type:"text/plain;charset=utf-8"}))
    link.download="boundtally-pilot.txt"
    link.click()
    setTimeout(()=>URL.revokeObjectURL(link.href),10000)
  }
  plan()
  get("copyInstall").onclick=async()=>{
    try{
      await navigator.clipboard.writeText(document.querySelector("#install pre").textContent)
      get("copied").textContent="Commands copied."
    }catch{
      get("copied").textContent="Select the commands above to copy them manually."
    }
  }
})()
