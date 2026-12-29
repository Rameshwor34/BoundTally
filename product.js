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

// A guided example only. Each transition represents an explicit visitor action.
;(()=>{
  const byId=id=>document.getElementById(id)
  const panel=byId("policyDemo")
  const steps=panel.querySelectorAll(".changeSteps li")
  const choices=panel.querySelectorAll("#changeActions button")
  const money=n=>"$"+n.toLocaleString("en-US")
  const initialHeading=byId("changeHeading").textContent
  const initialMessage=byId("changeMessage").textContent
  let posted=false
  const scenes={
    preview:["Preview",initialHeading,initialMessage],
    pending:["Pending","A second admin must review",
      "Mia submitted the only pending proposal. The $10,000 limit still applies. Try approving as Mia or switch to Arun for an independent review."],
    self:["Blocked","Mia cannot approve her own change",
      "Her proposal is still pending. Arun must check the projected exposure before the 15-minute window closes."],
    review:["In review","Check the latest figures",
      "Arun sees $6,200 in exposure. The proposed limit would leave $8,800 available. Approve now or see what happens if another charge arrives first."],
    changed:["New activity","The projection changed",
      "A $700 charge brought exposure to $6,900. Arun's preview still assumes $6,200. Try confirming with that older snapshot."],
    stale:["Blocked","The previous review no longer applies",
      "The journal changed and the proposal's figures are stale. Mia must preview and replace the proposal. Arun must then review the new figures."],
    expired:["Expired","The approval window closed",
      "Fifteen simulated minutes passed without approval. The original limit remains in effect. A new proposal is required."],
    withdrawn:["Withdrawn","Mia withdrew the proposal",
      "The request is closed. The original limit stays in effect and there is nothing left for Arun to approve."],
    approved:["Approved","The new limit is active",""]
  }
  function show(stage){
    if(stage==="preview")posted=false
    if(stage==="changed")posted=true
    const approved=stage==="approved"
    const closed=approved||stage==="withdrawn"||stage==="expired"
    const reviewer=["review","changed","stale","approved"].includes(stage)
    const exposure=posted?6900:6200
    const limit=approved?15000:10000
    const [label,title,message]=scenes[stage]
    const pending=stage==="pending"||stage==="self"
    const available=money(limit-exposure)
    panel.dataset.stage=stage
    panel.classList.toggle("chargePosted",posted)
    byId("changeBadge").textContent=label
    byId("activeLimit").textContent=money(limit)
    byId("proposedLabel").textContent=approved?"Previous":closed?"Requested":"Proposed"
    byId("demoTarget").textContent=approved?"$10,000":"$15,000"
    byId("demoExposure").textContent=money(exposure)
    byId("demoAvailable").textContent=available
    byId("actorMark").textContent=reviewer?"A":"M"
    byId("actorName").textContent=reviewer?"Arun · Second admin":"Mia · Proposer"
    byId("demoTime").textContent=stage==="expired"?"Time elapsed":closed?"Closed":"15 min window"
    byId("previewNote").textContent=stage==="preview"?"Mia checks the change.":
      posted&&["review","approved"].includes(stage)?"Mia replaced the proposal.":"Mia proposed a $5,000 increase."
    byId("reviewNote").textContent=approved?"Arun approved a fresh preview.":
      closed?"Review closed without approval.":stage==="changed"||stage==="stale"?"The preview is out of date.":
      stage==="review"?"Arun reviewed "+money(exposure)+" of exposure.":"A different administrator must confirm."
    byId("publishNote").textContent=approved?"The daily limit is now $15,000.":"The $10,000 limit still applies."
    steps.forEach((step,i)=>{
      const current=stage==="preview"?0:approved?2:1
      step.classList.toggle("complete",i<current||approved)
      if(!closed&&i===current)step.setAttribute("aria-current","step")
      else step.removeAttribute("aria-current")
    })
    byId("changeHeading").textContent=title
    byId("changeMessage").textContent=approved
      ?"Arun confirmed the change. Exposure stays at "+money(exposure)+", leaving "+available+" under the new $15,000 limit."
      :stage==="review"&&posted
        ?"Mia replaced the proposal. Arun reviewed $6,900 of exposure in the new snapshot. The increase would leave $8,100 available."
        :message
    byId("approveLimit").textContent=stage==="changed"?"Try the previous approval":"Approve increase"
    const actions={
      proposeLimit:stage==="preview",reviewLimit:pending,trySelf:stage==="pending",
      withdrawLimit:pending,approveLimit:stage==="review"||stage==="changed",
      postCharge:stage==="review"&&!posted,refreshLimit:stage==="stale",
      expireLimit:stage!=="preview"&&!closed,repeatLimit:closed
    }
    for(const button of choices)button.hidden=!actions[button.id]
    panel.querySelector("#changeActions button:not([hidden])").focus({preventScroll:true})
    panel.querySelector(".changeDesk").scrollIntoView({block:"nearest"})
  }
  const next={
    proposeLimit:"pending",reviewLimit:"review",trySelf:"self",withdrawLimit:"withdrawn",
    postCharge:"changed",refreshLimit:"review",expireLimit:"expired",resetLimit:"preview",repeatLimit:"preview"
  }
  for(const [id,stage] of Object.entries(next))byId(id).onclick=()=>show(stage)
  byId("approveLimit").onclick=()=>show(panel.dataset.stage==="changed"?"stale":"approved")
  function openDemo(){
    byId("changeTitle").focus({preventScroll:true})
    panel.scrollIntoView({block:"start"})
  }
  byId("pilotDemoLink").onclick=openDemo
  byId("openChangeDemo").addEventListener("click",event=>{
    if(event.ctrlKey||event.metaKey||event.shiftKey||event.altKey||event.defaultPrevented)return
    window.addEventListener("hashchange",()=>requestAnimationFrame(()=>{
      if(location.hash==="#pilot")openDemo()
    }),{once:true})
  })
})()
