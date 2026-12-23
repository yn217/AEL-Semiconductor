/** docs/64 §9.3: independence risk, stale evidence and unknown shown by DOM state (not a PASS). */
const assert=require('node:assert/strict')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')
const {spawn}=require('node:child_process')
const {createInterface}=require('node:readline')
const {resolve}=require('node:path')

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
    await page.evaluate(async ()=>{
      const m=await import('/reference-scoreboard.mjs')
      const ev=[{id:'E1',state:'stale',reason:'model version changed',kept:true},{id:'E2',state:'current',reason:'',kept:false},
        {id:'E3',state:'unknown',reason:'model version not recorded',kept:false},{id:'E4',state:'excluded',reason:'x',kept:false}]
      const p=(status,s,pr)=>({snapshotId:s,profileId:pr,independence:{status,independentOracle:false,reasons:['r']},
        evidence:ev,runner:{allowed:false,reason:'no permitted runner'}})
      for(const [id,data,ctx] of [['risk',p('risk','S1','P1'),{snapshot:'S1',profile:'P1'}],
        ['unk',p('unknown','S1','P1'),{snapshot:'S1',profile:'P1'}],['old',p('risk','S1','P1'),{snapshot:'S2',profile:'P1'}],
        ['none',null,{snapshot:'S1',profile:'P1'}]]){
        const host=document.createElement('div');host.id=id;document.body.append(host)
        m.renderReferenceScoreboard(host,data,ctx)
      }
    })
    assert.equal(await page.locator('#risk [data-role="independence"]').getAttribute('data-value'),'risk')
    assert.match(await page.locator('#risk [data-role="independence"]').innerText(),/同一誤りリスク/)
    assert.equal(await page.locator('#risk [data-role="runner"]').getAttribute('data-value'),'denied')
    assert.equal(await page.locator('#risk [data-id="E1"] [data-field="state"]').getAttribute('data-state'),'stale')
    assert.equal(await page.locator('#risk [data-id="E2"] [data-field="state"]').innerText(),'current')
    assert.match(await page.locator('#risk [data-id="E3"] [data-field="state"]').innerText(),/未判定/)
    assert.equal(await page.locator('#risk [data-id="E3"] [data-field="state"]').getAttribute('data-state'),'unknown')
    assert.equal(await page.locator('#unk [data-role="independence"]').getAttribute('data-state'),'unknown')
    assert.match(await page.locator('#unk [data-role="independence"]').innerText(),/^未判定/)
    assert.equal(await page.locator('#old').getAttribute('data-state'),'stale')
    assert.equal(await page.locator('#old [data-role="independence"]').getAttribute('data-state'),'stale')
    assert.equal(await page.locator('#none [data-status="missing"]').count(),1)
    console.log('reference scoreboard browser ok')
  }finally{
    if(browser)await browser.close()
    if(server)server.kill()
  }
}
run().catch(e=>{console.error(e);process.exit(1)})
