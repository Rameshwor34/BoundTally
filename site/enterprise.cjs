const {chromium}=require("playwright")
const assert=require("node:assert/strict")
const fs=require("node:fs")
const demoPath=fs.existsSync(".agentshield/demo")?".agentshield/demo/":".boundtally/demo/"
const credentials=JSON.parse(fs.readFileSync(demoPath+"credentials.json","utf8"))
async function smoke(channel,width){
  const browser=await chromium.launch({channel})
  try{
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
        await page.getByRole("button",{name:"Preview impact"}).click()
        await page.getByText("Projected availability").waitFor()
        assert.equal(await page.locator("#content tbody tr").count(),6)
        const publish=page.getByRole("button",{name:"Publish revision"})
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
;(async()=>{for(const c of process.argv.slice(2))await smoke(c,1440);await smoke(process.argv[2],390)})().catch(e=>{console.error(e);process.exitCode=1})
