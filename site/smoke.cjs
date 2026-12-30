const {chromium}=require("playwright")
const assert=require("node:assert/strict")
// Exercise each saved pricing row through the same selectors a reader uses.
async function compareStudy(page,url){
  const data=await (await page.request.get(new URL("coverage.json",url).href)).json()
  assert.equal(data.rows.length,64)
  const fmt=n=>n.toLocaleString("en-US")
  for(const row of data.rows){
    await page.selectOption("#callMix",row.profile)
    await page.selectOption("#coverCount",String(row.gamma))
    await page.selectOption("#errorCount",String(row.wrong))
    await page.selectOption("#tracePolicy",row.policy)
    const bar=page.locator("#lossBars ."+row.policy)
    assert.equal(await bar.locator("meter").getAttribute("value"),String(row.worst_loss))
    assert.equal(await bar.locator(".meanCalls").textContent(),(row.admitted/row.orders).toFixed(2))
    assert.equal(await bar.locator(".breachCases").textContent(),fmt(row.breaches)+" / "+fmt(row.cases))
    const cells=await page.locator("#admissions span").allTextContents()
    assert.deepEqual(cells,[...row.witness.admitted].map(k=>k+(row.witness.wrong.includes(k)?4:1)))
    assert.ok((await page.innerText("#traceTotal")).startsWith(row.worst_loss+" units lost"))
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
  }
}

async function checkStaticReader(browser,articles){
  const reader=await browser.newPage({viewport:{width:375,height:720},javaScriptEnabled:false})
  try{
    for(const article of articles){
      const response=await reader.goto(article)
      assert.ok(response.ok() && response.headers()["content-type"].includes("text/html"),article)
      await reader.evaluate(()=>document.fonts.ready)
      assert.ok(await reader.evaluate(()=>{
        const body=document.querySelector("article")
        return body?.querySelector("h2") && document.querySelectorAll("h1").length===1 &&
          !/\\(Gamma|leq|mathcal|operatorname|sum)\b/.test(body.innerText) &&
          document.documentElement.scrollWidth<=innerWidth+1 &&
          [...body.querySelectorAll(".equation>div")].every(el=>el.scrollWidth<=el.clientWidth+1) &&
          [...body.querySelectorAll("table")].every(el=>el.parentElement.tabIndex===0)
      }),article)
      if(article.endsWith("/THEORY.html")){
        assert.equal(await reader.locator(".equation math").count(),24)
        assert.ok(await reader.locator("#gamma").isDisabled())
      }
    }
  }finally{await reader.close()}
}

async function smoke(channel,width){
  const browser=await chromium.launch({channel})
  try{
    const page=await browser.newPage({viewport:{width,height:900}})
    page.setDefaultTimeout(15000)
    const errors=[]
    const url = process.env.LAB_URL || "http://127.0.0.1:8124/"
    page.on("pageerror",e=>errors.push(e.message))
    page.on("response",r=>{if(r.status()>=400)errors.push(r.url())})
    page.on("request",r=>{
      if(/^https?:/.test(r.url()) && new URL(r.url()).origin!==new URL(url).origin)errors.push(r.url())
    })
    page.on("console",msg=>{if(msg.type()==="error")console.error(msg.text())})
    const paths=[]
    page.on("request",r=>paths.push(new URL(r.url()).pathname.split("/").pop()))
    await page.goto(url)
    if(width===390){
      let reachedMenu=false
      for(let i=0;i<20;i++){
        await page.keyboard.press("Tab")
        if(await page.evaluate(()=>document.activeElement.id==="menu")){reachedMenu=true; break}
      }
      assert.ok(reachedMenu,"mobile menu must be reachable by keyboard")
      const menu=page.locator("#menu")
      assert.equal(await menu.getAttribute("aria-controls"),"primary-nav")
      assert.equal(await page.locator("nav#primary-nav").count(),1)
      assert.equal(await menu.getAttribute("aria-expanded"),"false")
      await page.keyboard.press("Enter")
      assert.equal(await menu.getAttribute("aria-expanded"),"true")
      assert.ok(await page.locator("nav").isVisible())
      assert.ok(await page.locator("nav a").first().evaluate(el=>el===document.activeElement),"keyboard opening focuses first link")
      await page.keyboard.press("Tab")
      assert.ok(await page.locator("nav a").nth(1).evaluate(el=>el===document.activeElement),"Tab reaches the next nav link")
      await page.keyboard.press("Escape")
      assert.equal(await menu.getAttribute("aria-expanded"),"false")
      assert.equal(await page.evaluate(()=>document.activeElement.id),"menu")
      assert.ok(!(await page.locator("nav").isVisible()))
      await menu.click()
      assert.equal(await menu.getAttribute("aria-expanded"),"true")
      assert.ok(await page.locator("nav a").first().evaluate(el=>el===document.activeElement),"pointer opening focuses first link")
      await page.keyboard.press("Escape")
      assert.equal(await menu.getAttribute("aria-expanded"),"false")
    }

    async function visit(target){
      if(await page.locator("#menu").isVisible())await page.click("#menu")
      await page.click('nav a[href="#'+target+'"]')
      await page.waitForSelector("#"+target+":visible")
    }
    assert.ok(await page.locator("#overview").isVisible())
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
    await page.screenshot({path:"build/product-"+channel+width+".png",fullPage:true})
    await page.locator("#offer").press("End")
    assert.match(await page.innerText("#decision"),/Refuse.*|over limit/)
    assert.equal(await page.innerText("#projected"),"$12,200")
    await page.locator("#offer").press("Home")
    assert.match(await page.innerText("#decision"),/Allow/)
    await page.click('.intro a[href="#pilot"]')
    await page.selectOption("#case","files")
    await page.fill("#cap","7501")
    await page.locator("#portion").press("End")
    assert.match(await page.innerText("#shares"),/Offline 7,501 records/)
    const [brief]=await Promise.all([page.waitForEvent("download"),page.click("#planner button")])
    const text=require("node:fs").readFileSync(await brief.path(),"utf8")
    assert.match(text,/File sharing/)
    assert.match(text,/7,501 records/)
    await page.click("#pilotDemoLink")
    for(const [id,stage] of [
      ["proposeLimit","pending"],["trySelf","self"],["reviewLimit","review"],["postCharge","changed"],
      ["approveLimit","stale"],["refreshLimit","review"],["approveLimit","approved"]
    ]){
      await page.click("#"+id)
      assert.equal(await page.getAttribute("#policyDemo","data-stage"),stage)
      assert.equal(await page.innerText("#activeLimit"),stage==="approved"?"$15,000":"$10,000")
    }
    assert.equal(await page.innerText("#demoAvailable"),"$8,100")
    for(const [id,stage] of [["expireLimit","expired"],["withdrawLimit","withdrawn"]]){
      await page.click("#resetLimit")
      await page.click("#proposeLimit")
      await page.click("#"+id)
      assert.equal(await page.getAttribute("#policyDemo","data-stage"),stage)
      assert.equal(await page.innerText("#activeLimit"),"$10,000")
    }
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
    assert.ok(!paths.some(p=>["engine.zip","worker.js","external.json","banking.json"].includes(p)))
    await visit("inspect")
    await page.waitForSelector("#gradePolicy:enabled",{timeout:60000})
    await page.click("#gradePolicy")
    await page.waitForSelector("#policyResult .grade-D")
    assert.equal(await page.locator("#policyResult .issue").count(),3)
    assert.match(await page.innerText("#policyResult"),/BT019/)
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
    const [review]=await Promise.all([page.waitForEvent("download"),page.click("#saveReview")])
    const contents=require("node:fs").readFileSync(await review.path(),"utf8")
    assert.ok(!contents.includes("DEMO-")&&!contents.includes("25000"))
    assert.equal(JSON.parse(contents).grade,"D")
    await page.uncheck("#comparePolicy")
    assert.ok(await page.locator("#saveReview").isHidden())
    await page.click("#gradePolicy")
    await page.waitForSelector("#policyResult .grade-A")
    await page.fill("#draftPolicy","confidential-invalid")
    await page.click("#gradePolicy")
    await page.getByText("Unable to read the policy.",{exact:false}).waitFor()
    assert.ok(!(await page.innerText("#policyResult")).includes("confidential-invalid"))
    await visit("lab")
    await page.waitForSelector("#run:enabled")
    await page.click("#run")
    await page.getByText("LIVE RUN").waitFor()
    assert.match(await page.innerText("#bars"),/2.38×/)
    assert.match(await page.innerText("#bars"),/0.25×/)
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
    await page.screenshot({path:"build/"+channel+width+".png",fullPage:true})
    await page.locator("#events summary").first().press("Enter")
    assert.match(await page.innerText("#events"),/proposed/)
    await page.check("#forged")
    assert.match(await page.innerText("#source"),/PREVIOUS SETTINGS/)
    assert.equal(await page.locator("#download").getAttribute("href"),null)
    await page.selectOption("#attack","bulk_share")
    await page.locator("#wrong").press("End")
    await page.click("#run")
    await page.waitForSelector("#run:enabled")
    assert.match(await page.innerText("#note"),/exceeds/)
    const [download]=await Promise.all([page.waitForEvent("download"),page.click("#download")])
    await visit("check")
    await page.setInputFiles("#file",await download.path())
    await page.click("#verify")
    await page.getByText(/Verified chains/).waitFor()
    await page.fill("#head","0".repeat(64))
    await page.click("#verify")
    await page.getByText(/different trusted head/).waitFor()
    await page.fill("#head","")
    await page.setInputFiles("#file",{name:"bad.json",mimeType:"application/json",buffer:Buffer.from("{}")})
    await page.click("#verify")
    await page.getByText(/invalid report envelope/).waitFor()
    await visit("results")
    await page.waitForSelector("#modeltable tr:nth-child(11)")
    await page.waitForSelector("#caseTrace:visible")
    assert.equal(await page.innerText("#lossBars .per_call .breachCases"),"399 / 756")
    assert.equal(await page.innerText("#lossBars .grouped .breachCases"),"0 / 756")
    assert.match(await page.innerText("#traceTotal"),/25 units lost/)
    await page.selectOption("#tracePolicy","grouped")
    assert.match(await page.innerText("#traceTotal"),/10 units lost/)
    await page.selectOption("#errorCount","2")
    assert.equal(await page.innerText("#lossBars .grouped .breachCases"),"424 / 756")
    await page.selectOption("#coverCount","2")
    assert.equal(await page.innerText("#lossBars .grouped .breachCases"),"0 / 756")
    await page.click("#clearance summary")
    assert.match(await page.innerText("#reviewFinding"),/210 \/ 252/)
    await page.selectOption("#trustError","1")
    assert.match(await page.innerText("#reviewFinding"),/0 \/ 252/)
    await page.selectOption("#callMix","balanced")
    assert.equal(await page.innerText("#lossBars .grouped .breachCases"),"0 / 5,040")
    if(width===390)await compareStudy(page,url)
    await page.waitForSelector("#sizes meter")
    await page.waitForSelector("#throughput meter")
    assert.match(await page.innerText("#throughput"),/17.31×/)
    await page.selectOption("#loadProfile","2")
    assert.match(await page.innerText("#throughput"),/12.88×/)
    assert.match(await page.innerText("#sizes"),/3,052,078 bytes/)
    await page.selectOption("#measure","own_download")
    assert.match(await page.innerText("#sizes"),/58,692 bytes/)
    await page.waitForSelector("#banktable tr:nth-child(4)")
    assert.match(await page.innerText("#bankFinding"),/Same clean/)
    await page.selectOption("#bankMode","ledger")
    assert.match(await page.innerText("#bankFinding"),/91 versus 0/)
    await page.selectOption("#bankMode","directory")
    assert.match(await page.innerText("#bankFinding"),/5 more clean tasks/)
    assert.match(await page.innerText("#banktable"),/108 \/ 144/)
    assert.match(await page.innerText("#modelnote"),/200 episodes/)
    await page.waitForSelector("#fleetRows .fleet-shield_packed")
    assert.match(await page.innerText("#finding"),/tied/)
    await page.selectOption("#mix","skew")
    assert.match(await page.innerText("#finding"),/1.67 percentage points/)
    await page.selectOption("#faults","2")
    assert.match(await page.innerText(".fleet-shield_packed"),/100 \/ 100/)
    assert.match(await page.innerText(".fleet-shield_g2"),/0 \/ 100/)
    await page.selectOption("#demand","0.01")
    assert.match(await page.innerText(".fleet-shield_g2_packed"),/40.45%/)
    assert.equal(await page.locator(".fleet-progent_packed td:last-child").innerText(),"15 / 100")
    assert.equal(await page.locator(".fleet-shield_g2_packed td:last-child").innerText(),"0 / 100")
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
    await page.selectOption("#demand","0.09")
    assert.equal(await page.locator("#fleetRows tbody tr").count(),10)
    await page.selectOption("#demand","")
    await page.selectOption("#faults","0")
    assert.equal(await page.locator("#fleetRows .breached").count(),1)
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
    const links=await page.locator("#results a").evaluateAll(list=>list.map(a=>a.href))
    assert.ok(!links.some(link=>link.endsWith(".md")))
    const articles=[...new Set(links.filter(link=>link.endsWith(".html")))]
    assert.equal(articles.length,14)
    for(const href of links){
      assert.equal(new URL(href).origin,new URL(url).origin)
      assert.equal((await page.request.get(href)).status(),200)
    }
    await page.click('.mast a[href="#install"]')
    await page.getByText(/python examples\/finance\/demo/).waitFor()
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
    await visit("results")
    await page.click("#results .proofLink")
    await page.waitForURL("**/THEORY.html")
    await page.evaluate(()=>document.fonts.ready)
    assert.ok(await page.locator("article math").count()>130)
    assert.equal(await page.locator(".equation math").count(),24)
    assert.equal(await page.locator(".katex-error, [style]").count(),0)
    assert.ok(await page.evaluate(()=>document.fonts.check("16px KaTeX_Main") &&
      [...document.querySelectorAll(".equation>div")].every(x=>x.clientWidth>=x.scrollWidth-1)))
    await page.locator(".meta a").click()
    await page.waitForURL("**/THEORY.html#worked-example")
    for(const [n,before,after,outcome] of [
      [0,"620","670","Admit"],[1,"800","900","Admit"],
      [2,"920","1,020","Refuse"],[3,"960","1,060","Refuse"]
    ]){
      await page.locator("#gamma").fill(String(n))
      assert.equal(await page.innerText("#before"),before)
      assert.equal(await page.innerText("#after"),after)
      assert.ok((await page.innerText("#outcome")).startsWith(outcome))
      assert.match(await page.innerText("#remaining"), [/reserves 50/, /reserves 100/, /80 available/, /40 available/][n])
    }
    if(width<920)await page.click(".mobile-nav")
    await page.click('nav a[href^="#theorem-1-"]')
    await page.waitForURL("**/THEORY.html#theorem-1-loss-stays-within-budget")
    for(const article of articles){
      await page.goto(article)
      await page.evaluate(()=>document.fonts.ready)
      // Check generated navigation too, including the gamma in the pilot heading.
      assert.ok(!(await page.locator("aside nav").textContent()).includes("$"),article)
      if(article.endsWith("/RESULTS.html"))assert.ok(await page.locator("aside nav math").count()>0)
      assert.equal(await page.locator("math").count(),await page.locator('math annotation[encoding="application/x-tex"]').count())
      assert.equal(await page.locator(".katex-error, [style]").count(),0)
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth &&
        document.querySelector("article h2") && [...document.querySelectorAll('a[href^="#"]')]
          .every(link=>document.getElementById(link.hash.slice(1)))))
    }
    if(width===390){
      await checkStaticReader(browser,articles)
      const recovery=await browser.newPage({viewport:{width,height:900}})
      let injected=false
      await recovery.route("**/worker.js",route=>{
        if(!injected){injected=true; return route.abort()}
        return route.continue()
      })
      await recovery.goto(new URL("#lab",url).href)
      await recovery.waitForSelector("#retry:visible")
      assert.ok(injected)
      assert.equal(await recovery.innerText("#run"),"Engine unavailable")
      assert.ok(await recovery.locator("#run").isDisabled())
      await recovery.goto(new URL("#inspect",url).href)
      const draft=await recovery.inputValue("#draftPolicy")+"\n# retain this draft"
      await recovery.fill("#draftPolicy",draft)
      await recovery.click("#retry")
      await recovery.waitForSelector("#gradePolicy:enabled",{timeout:60000})
      assert.equal(await recovery.inputValue("#draftPolicy"),draft)
      assert.equal(await recovery.innerText("#status"),"")
      await recovery.click("#gradePolicy")
      await recovery.waitForSelector("#policyResult .grade-D")
      assert.ok(await recovery.locator("#retry").isHidden())
      await recovery.route("**/model.json",route=>route.abort(),{times:1})
      await recovery.goto(new URL("#results",url).href)
      await recovery.waitForSelector("#modeltable button")
      await recovery.waitForSelector("#banktable table")
      await recovery.click("#modeltable button")
      await recovery.waitForSelector("#modeltable tr:nth-child(11)")
      assert.equal(await recovery.locator("#modeltable table").count(),1)
      await recovery.goto(new URL("#inspect",url).href)
      assert.equal(await recovery.inputValue("#draftPolicy"),draft)
      await recovery.close()
    }
    assert.deepEqual(errors,[])
    console.log(channel,width,"passed")
  }finally{await browser.close()}
}
;(async()=>{for(const c of process.argv.slice(2))await smoke(c,1280);await smoke(process.argv[2],390)})().catch(e=>{console.error(e);process.exitCode=1})
