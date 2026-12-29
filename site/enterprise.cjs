const {chromium}=require("playwright")
const assert=require("node:assert/strict")
const fs=require("node:fs")
const fixtureOnly=process.argv.includes("--policy-fixture")
const channels=process.argv.slice(2).filter(x=>x!=="--policy-fixture")
function loadCredentials(){
  const demoPath=fs.existsSync(".agentshield/demo")?".agentshield/demo/":".boundtally/demo/"
  return JSON.parse(fs.readFileSync(demoPath+"credentials.json","utf8"))
}

// Keep all writes in this isolated, synthetic browser fixture. Real API tests
// exercise the corresponding transitions in a disposable PostgreSQL database.
async function policyFixture(browser,width){
  const page=await browser.newPage({viewport:{width,height:920}})
  page.setDefaultTimeout(6000)
  const errors=[], writes=[]
  const site="https://console.invalid/"
  const rows=["all","open","monthly_open"].flatMap(ledger=>["money_cents","records"].map(dimension=>
    ({ledger,dimension,remaining:800,budget:1000,exposure:200,nominal:150,surcharge:50})))
  const record=reference=>({intent:{kind:"payment",reference,recipient:"Example",amount:50},
    group:"partners",version:"v1",actors:["source-a"],offline:false})
  let rules={money_cents:{daily:1000,monthly_open:2500,open_pct:20},records:{daily:1000,monthly_open:2500,open_pct:20},
    gamma:2,rho:1,quota:50,catalog:[record("A1"),record("A2")]}
  const updated={...rules,money_cents:{...rules.money_cents,daily:2000},quota:60,
    catalog:[{...record("A1"),actors:["source-b"],offline:true},record("A3")]}
  let actor="admin",pending=null,dual=true,suspended=false,revision=1
  const now=1770000000
  const impact={sequence:3,before:rows,after:rows.map(r=>({...r,remaining:650})),
    catalog:{added:1,changed:1,removed:1},reviews_reset:0,checkpoint:"a".repeat(64)}
  const proposal={id:"f".repeat(32),revision,proposer:actor,rules:updated,suspended:null,
    preview:impact,checkpoint:"b".repeat(64),expires:now+600}
  function snapshot(){
    return {tenant:"Summit",actor,role:"admin",rules,now,revision,metrics:{},suspended,balances:rows,
      synthetic:true,alerts:[],operations:[],questions:[],grants:[],unknown:[],dual_control:dual,
      pending_policy:pending&&{...pending,can_approve:actor!==pending.proposer&&!pending.reason}}
  }
  page.on("pageerror",e=>errors.push(e.message))
  page.on("dialog",dialog=>dialog.accept())
  await page.route("**/*",async route=>{
    const request=route.request(), path=request.url().slice(site.length)
    if(request.url().startsWith(site)){
      if(["","console.js","console.css"].includes(path))
        return route.fulfill({path:"src/boundtally/enterprise/ui/"+(path||"index.html")})
      if(path==="api/state")return route.fulfill({json:snapshot()})
      if(path==="api/policy/preview")return route.fulfill({json:impact})
      if(["api/policy/propose","api/policy/decision","api/policy"].includes(path)){
        const body=request.postDataJSON()
        writes.push([path,body])
        if(path==="api/policy/propose")pending={...proposal,rules:body.rules??null,suspended:body.suspended??null,revision,proposer:actor}
        if(path==="api/policy/decision"){
          if(body.approve){rules=pending.rules??rules;suspended=pending.suspended??suspended;revision++}
          pending=null
        }
        if(path==="api/policy"){suspended=body.suspended??suspended;rules=body.rules??rules;revision++}
        return route.fulfill({json:{}})
      }
    }
    errors.push("unexpected fixture request")
    return route.abort()
  })
  const button=name=>page.getByRole("button",{name,exact:true})
  async function login(name){
    actor=name
    await page.fill("#credential","synthetic")
    await page.press("#credential","Enter")
    await page.locator("nav button").nth(5).click()
  }
  async function save(name,route,data){
    await button(name).click()
    await page.waitForSelector("#message:visible")
    assert.deepEqual(writes.shift(),["api/"+route,data])
  }
  const decide=approve=>({proposal:proposal.id,checkpoint:proposal.checkpoint,approve})
  try{
    await page.goto(site)
    await login("admin")
    await page.fill("textarea",JSON.stringify(updated))
    await button("Preview impact").click()
    await button("Submit for approval").waitFor()
    assert.equal(await button("Publish revision").count(),0)
    assert.deepEqual(writes,[])
    await save("Submit for approval","policy/propose",{revision,rules:updated,checkpoint:impact.checkpoint})
    assert.equal(await button("Approve and apply").count(),0)
    await button("Withdraw proposal").waitFor()
    await page.click("#logout")
    assert.equal(await page.innerText("#content"),"")
    await login("admin-west")
    await button("Approve and apply").waitFor()
    assert.equal(await page.locator(".proposal .rule-change").count(),2)
    assert.match(await page.innerText(".proposal"),/Submitted by admin/)
    await page.locator(".catalog-diff>summary").click()
    const records=page.locator(".catalog-record")
    assert.equal(await records.count(),3)
    assert.match(await records.first().innerText(),/actors, offline/)
    assert.match(await records.nth(1).innerText(),/Removed/)
    assert.match(await records.nth(2).innerText(),/Added/)
    await records.first().locator("summary").click()
    await page.waitForSelector(".record-pair pre")
    const pair=await page.locator(".record-pair pre").allTextContents()
    assert.deepEqual(pair.map(value=>JSON.parse(value)),[rules.catalog[0],updated.catalog[0]])
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
    await save("Approve and apply","policy/decision",decide(true))
    assert.deepEqual(JSON.parse(await page.locator("textarea").inputValue()),updated)
    await save("Pause admissions","policy",{revision,suspended:true})
    await button("Preview resuming admissions").click()
    await save("Submit for approval","policy/propose",{revision,suspended:false,checkpoint:impact.checkpoint})
    await save("Withdraw proposal","policy/decision",decide(false))
    assert.ok(suspended)
    pending={...proposal,reason:"projected impact changed, request a new proposal"}
    await page.click("#refresh")
    await page.getByText("Approval blocked").waitFor()
    assert.equal(await button("Approve and apply").count(),0)
    pending={...proposal,expires:now-1,reason:"Expired"}
    await page.click("#refresh")
    await page.getByText("Expired",{exact:true}).waitFor()
    await button("Decline proposal").waitFor()
    assert.equal(await button("Approve and apply").count(),0)
    await save("Decline proposal","policy/decision",decide(false))
    dual=false
    await page.click("#refresh")
    await button("Resume admissions").waitFor()
    await button("Preview impact").click()
    await save("Publish revision","policy",{revision,rules,checkpoint:impact.checkpoint})
    assert.deepEqual(errors,[])
    assert.deepEqual(writes,[])
  }finally{await page.close()}
}
async function smoke(channel,width){
  const browser=await chromium.launch({channel})
  try{
    await policyFixture(browser,width)
    if(fixtureOnly){console.log(channel,width,"policy fixture passed");return}
    const credentials=loadCredentials()
    const page=await browser.newPage({viewport:{width,height:920}})
    page.setDefaultTimeout(7500)
    const errors=[]
    const url=process.env.HUB_URL||"http://127.0.0.1:8789/"
    page.on("pageerror",e=>errors.push(e.message))
    page.on("request",r=>{if(/^https?:/.test(r.url()) && new URL(r.url()).origin!==new URL(url).origin)errors.push("unexpected origin")})
    await page.goto(url)
    async function login(role){
      await page.fill("#credential",credentials[role])
      await page.press("#credential","Enter")
      await page.waitForSelector("#workspace:visible")
    }
    async function leave(){
      await page.click("#logout")
      assert.equal(await page.innerText("#content"),"")
    }
    await login("Northstar/viewer")
    assert.match(await page.innerText("#content"),/Payments available/)
    await page.screenshot({path:"build/operations-"+channel+width+".png",fullPage:true})
    for(const b of await page.locator("nav button").all()){
      await b.click()
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
    }
    await leave()
    for(const [role,index,selector] of [["reviewer",2,".decision input"],["reconciler",3,".decision input"],["admin",5,"textarea"],["auditor",6,".primary"]]){
      await login("Northstar/"+role)
      await page.locator("nav button").nth(index).click()
      await page.waitForSelector("#content "+selector)
      if(role==="admin"){
        const draft=JSON.parse(await page.locator("textarea").inputValue())
        draft.gamma=draft.gamma===0?1:draft.gamma-1
        await page.fill("textarea",JSON.stringify(draft))
        await page.getByRole("button",{name:"Preview impact"}).click()
        await page.getByText("Projected availability").waitFor()
        assert.equal(await page.locator("#content tbody tr").count(),6)
        const publish=page.getByRole("button",{name:/^(Publish revision|Submit for approval)$/})
        await publish.waitFor()
        await page.fill("textarea","{}")
        assert.equal(await publish.count(),0)
        assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
      }
      if(role==="auditor"){
        const [dl]=await Promise.all([page.waitForEvent("download"),page.click("#content .primary")])
        const result=JSON.parse(fs.readFileSync(await dl.path()))
        assert.equal(result.entries.at(-1).event.format,"agentshield/2")
        assert.ok(!JSON.stringify(result).includes("Northstar"))
      }
      await leave()
    }
    await login("Summit/viewer")
    assert.doesNotMatch(await page.innerText("#workspace"),/Northstar/)
    assert.deepEqual(errors,[])
    console.log(channel,width,"passed")
  }finally{await browser.close()}
}
;(async()=>{for(const c of channels)await smoke(c,1440);await smoke(channels[0],390)})().catch(e=>{console.error(e);process.exitCode=1})
