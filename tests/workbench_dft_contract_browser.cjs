/** docs/49 §9.4: DFT mode/chain/memory/report tables from the Core view, judged by DOM, selected id and click log. */
const assert=require('node:assert/strict')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')
const {spawn}=require('node:child_process')
const {createInterface}=require('node:readline')
const {resolve}=require('node:path')

const row=(id,extra)=>({id,anchorRef:'ANC-'+id,span:{startLine:1,endLine:2},...extra})
const view=(snapshot,profile)=>({profile,snapshot,
  modes:{rows:[row('FUNC',{kind:'functional',entryConditions:['t=0'],exitConditions:'unknown',clockRefs:'unknown',resetRules:'unknown',scanEnableRule:'unknown'})],findings:[{code:'MODE_EXCLUSIVITY_UNKNOWN'}]},
  chains:{rows:[row('C1',{modeRef:'SCAN',clockDomainRef:'unknown',elementCount:2,phases:['shift','capture']})],findings:[]},
  memories:{rows:[row('M1',{status:'assigned',testRefs:['T1']}),row('M2',{status:'unassigned',testRefs:[]})],findings:[{code:'MEMORY_UNASSIGNED',id:'M2'}]},
  report:{rows:[row('T1',{memoryRef:'M1',result:'stale'}),row('T2',{memoryRef:'M2',result:'notRun'})],findings:[{code:'REPORT_STALE',id:'T1'}]}})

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
    await page.evaluate(async ([a,v])=>{
      const m=await import('/dft-contract.mjs')
      window.selectLog=[]
      for(const [id,data,ctx] of [['cur',v,{snapshot:'S1',profile:'P1'}],['oldsnap',v,{snapshot:'S2',profile:'P1'}],
        ['oldprof',v,{snapshot:'S1',profile:'P2'}],['none',null,{snapshot:'S1',profile:'P1'}]]){
        const host=document.createElement('div');host.id=id;document.body.append(host)
        m.renderDftContract(host,data,ctx,(section,sel)=>window.selectLog.push([id,section,sel&&sel.id]))
      }
    },[null,view('S1','P1')])
    assert.equal(await page.locator('#cur').getAttribute('data-state'),'current')
    const unknown=page.locator('#cur [data-role="modes"] [data-field="clockRefs"]')
    assert.equal(await unknown.getAttribute('data-state'),'unknown')
    assert.match(await unknown.innerText(),/未判定/)
    assert.equal(await page.locator('#cur [data-id="M2"] [data-field="status"]').innerText(),'unassigned')
    assert.equal(await page.locator('#cur [data-id="T2"] [data-field="result"]').getAttribute('data-state'),'unknown')
    assert.equal(await page.locator('#cur [data-id="T1"] [data-field="result"]').getAttribute('data-state'),'stale')
    assert.equal(await page.locator('#cur [data-role="findings"] li').count(),3)
    await page.locator('#cur [data-id="M2"]').click()
    assert.equal(await page.locator('#cur').getAttribute('data-selected'),'M2')
    assert.equal(await page.locator('#cur [data-id="M2"]').getAttribute('aria-selected'),'true')
    await page.locator('#cur [data-id="C1"]').click()
    assert.equal(await page.locator('#cur [aria-selected="true"]').count(),1)
    assert.deepEqual(await page.evaluate(()=>window.selectLog),[['cur','memories','M2'],['cur','chains','C1']])
    for(const id of ['oldsnap','oldprof']){
      assert.equal(await page.locator('#'+id).getAttribute('data-state'),'stale')
      assert.equal(await page.locator(`#${id} [data-id="M1"] [data-field="status"]`).getAttribute('data-state'),'stale')
    }
    assert.equal(await page.locator('#none [data-status="missing"]').count(),1)
    console.log('dft contract browser ok')
  }finally{
    if(browser)await browser.close()
    if(server)server.kill()
  }
}
run().catch(e=>{console.error(e);process.exit(1)})
