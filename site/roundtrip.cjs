// Exercise the complete operator-to-lab path entirely on loopback with a synthetic account.
const {chromium}=require("playwright")
const assert=require("node:assert/strict")
const fs=require("node:fs")
const demoPath=fs.existsSync(".agentshield/demo")?".agentshield/demo/":".boundtally/demo/"
const lab="http://127.0.0.1:"+(Number(process.argv[2])||8124)+"/"
const hub="http://127.0.0.1:8789/"
async function main(){
  const cfg=JSON.parse(fs.readFileSync(demoPath+"access.json","utf8"))
  assert.equal(cfg.synthetic,true)
  const browser=await chromium.launch({channel:"chrome"})
  try{
    const ctx=await browser.newContext()
    const page=await ctx.newPage()
    page.setDefaultTimeout(25000)
    let failOnce=true
    await ctx.route("**/*",async route=>{
      const url=new URL(route.request().url())
      if(![new URL(lab).origin,new URL(hub).origin].includes(url.origin))return route.abort()
      if(url.pathname==="/engine.zip"&&failOnce){
        failOnce=false
        return route.abort()
      }
      return route.continue()
    })
    await page.goto(hub)
    const credentials=JSON.parse(fs.readFileSync(demoPath+"credentials.json","utf8"))
    await page.fill("#credential",credentials["Northstar/auditor"])
    await page.press("#credential","Enter")
    await page.getByRole("button",{name:"Audit export"}).click()
    const [file]=await Promise.all([page.waitForEvent("download"),page.getByRole("button",{name:"Download report"}).click()])
    const head=await page.locator("#content code").nth(1).innerText()
    assert.match(head,/^[0-9a-f]{64}$/)
    await page.click("#logout")
    await page.goto(lab+"#check")
    await page.waitForSelector("#retry:visible")
    assert.equal(failOnce,false)
    await page.click("#retry")
    await page.waitForSelector("#verify:enabled")
    await page.setInputFiles("#file",await file.path())
    await page.fill("#head",head)
    await page.click("#verify")
    await page.getByText(/Trusted head matched/).waitFor()
    const answer=await page.innerText("#answer")
    assert.match(answer,/individual charges and windows replayed/)
    assert.match(answer,/monthly_open \/ money_cents/)
    assert.match(answer,/monthly_open \/ records/)
    console.log("Passed synthetic v2 console export, worker restart and independent browser verification")
  }finally{await browser.close()}
}
main().catch(e=>{console.error(e);process.exitCode=1})
