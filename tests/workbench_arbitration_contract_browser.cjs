/** docs/43 §9.4: requester table, grant/accept timeline and pointer update from the real read API, judged by DOM. */
const assert=require('node:assert/strict')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')
const {spawn}=require('node:child_process')
const {createInterface}=require('node:readline')
const {resolve}=require('node:path')

const contract=(snapshot,profile)=>({snapshot,profile,
  requesters:[{id:'initiator0',index:0},{id:'initiator1',index:1}],
  eligibility:{rule:'request and state==IDLE',anchor:'REQ-AWA-001',text:'t'},
  pointerUpdate:{event:'transaction-complete',formula:'pointerPost = (owner + 1) mod N',anchor:'REQ-AWA-006'},
  pointerReset:0,fairness:{bound:'unknown',unit:'unknown',scope:'assumption-bound'},
  unknowns:['lock rule','round robin start point on simultaneous request']})
const payload=(snapshot,profile)=>({contract:contract(snapshot,profile),
  fairnessJudgment:{status:'unknown',missing:['bound'],reason:'x'},
  requesterTable:{rows:[{requester:'initiator0',request:true,eligible:null},
    {requester:'initiator1',request:false,eligible:false}],selected:'unknown'},
  timeline:{status:'current',issues:[{cycle:3,issue:'complete by non-owner'}],events:[
    {cycle:1,kind:'grant_present',requester:1,pointerPre:0,pointerPost:0,owner:null},
    {cycle:2,kind:'accept',requester:1,pointerPre:0,pointerPost:0,owner:1},
    {cycle:5,kind:'complete',requester:1,pointerPre:0,pointerPost:0,owner:null}]}})

async function run(){
  let browser,server
  try{
    let url=process.env.AEL_WORKBENCH_URL
    if(!url){
      server=spawn(process.env.AEL_PYTHON||'python',['-u','-c','from serve import run; run(port=0)'],{cwd:resolve(__dirname,'..')})
      const lines=createInterface({input:server.stdout})
      url=await new Promise((ok,fail)=>{
        const timer=setTimeout(()=>fail(Error('Server startup timed out')),30000)
        server.once('error',fail)
        lines.on('line',l=>{const m=l.match(/http:\/\/127\.0\.0\.1:\d+\//);if(m){clearTimeout(timer);ok(m[0])}})
      })
    }
    browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']})
    const page=await browser.newPage()
    await page.goto(url)
    await page.evaluate(async ([a,b])=>{
      const m=await import('/arbitration-contract.mjs')
      for(const [id,data,ctx] of [['cur',a,{snapshot:'S1',profile:'P1'}],['old',a,{snapshot:'S2',profile:'P1'}],
        ['none',null,{snapshot:'S1',profile:'P1'}],['nopointer',b,{snapshot:'S1',profile:'P1'}]]){
        const host=document.createElement('div');host.id=id;document.body.append(host)
        m.renderArbitrationContract(host,data,{...ctx,onAnchor:id=>{host.dataset.opened=id}})
      }
    },[payload('S1','P1'),(()=>{const p=payload('S1','P1');p.contract.pointerUpdate=null;return p})()])
    assert.equal(await page.locator('#cur').getAttribute('data-state'),'current')
    assert.match(await page.locator('#cur [data-role="pointer-update"]').innerText(),/pointerPost = \(owner \+ 1\) mod N/)
    const unknownRow=page.locator('#cur [data-requester="initiator0"] [data-field="eligible"]')
    assert.equal(await unknownRow.getAttribute('data-state'),'unknown')
    assert.match(await unknownRow.innerText(),/未判定/)
    assert.equal(await page.locator('#cur [data-requester="initiator1"] [data-field="eligible"]').getAttribute('data-state'),'known')
    assert.equal(await page.locator('#cur [data-role="selected"]').getAttribute('data-state'),'unknown')
    assert.match(await page.locator('#cur [data-role="selected"]').innerText(),/未判定/)
    assert.equal(await page.locator('#cur [data-role="fairness"]').getAttribute('data-state'),'unknown')
    assert.equal(await page.locator('#cur [data-role="timeline"] tbody tr').count(),3)
    assert.equal(await page.locator('#cur [data-role="unknowns"] li').count(),2)
    assert.match(await page.locator('#cur [data-role="issues"]').innerText(),/complete by non-owner/)
    assert.equal(await page.locator('#old').getAttribute('data-state'),'stale')
    assert.equal(await page.locator('#old [data-anchor]').count(),0)
    await page.locator('#cur [data-anchor="REQ-AWA-006"]').click()
    assert.equal(await page.locator('#cur').getAttribute('data-opened'),'REQ-AWA-006')
    assert.equal(await page.locator('#old [data-role="timeline"] [data-field="pointer"]').first().getAttribute('data-state'),'stale')
    assert.equal(await page.locator('#none [data-status="missing"]').count(),1)
    assert.equal(await page.locator('#nopointer [data-role="pointer-update"]').getAttribute('data-state'),'unknown')
    assert.match(await page.locator('#nopointer [data-role="pointer-update"]').innerText(),/未判定/)
    console.log('arbitration contract browser ok')
  }finally{
    if(browser)await browser.close()
    if(server)server.kill()
  }
}
run().catch(e=>{console.error(e);process.exit(1)})
