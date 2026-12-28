/** docs/54 9.4 / 54-AT-04: diagnostics -> both IP spec/RTL navigation, judged by DOM and selection log. */
const assert=require('node:assert/strict')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')
const {spawn}=require('node:child_process')
const {createInterface}=require('node:readline')
const {resolve}=require('node:path')

const a=(instanceRef,role,anchorId)=>({instanceRef,role,anchorId})
const payload={findings:[
  {id:'SOC-D01',ruleId:'width',snapshot:'S1',profile:'P1',classification:'fail',hierarchyPath:['top','u0'],
   sourceAnchors:[a('ipA','spec','A1'),a('ipA','rtl','A2'),a('ipB','spec','B1')],dependencyRefs:['d1','d2']},
  {id:'SOC-D05',ruleId:'ver',snapshot:'S0',profile:'P1',classification:'pass',hierarchyPath:['top','u1'],sourceAnchors:[a('ipA','spec','OLD')]},
],exploration:{rows:[{candidateId:'C1',category:'concurrent_operation',ipRefs:['ipA','ipB'],state:'unexplored',obligationRef:'OB1'}]}}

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
    await page.evaluate(async payload=>{
      const m=await import('/soc-consistency.mjs')
      const host=document.createElement('div');host.id='soc';document.body.append(host)
      window.__sel=[]
      m.renderSocConsistency(host,payload,{snapshot:'S1',profile:'P1'},s=>window.__sel.push(s))
    },payload)
    const row=page.locator('[data-finding="SOC-D01"]')
    assert.equal(await row.getAttribute('data-state'),'fail')
    assert.equal(await page.locator('[data-finding="SOC-D05"]').getAttribute('data-state'),'stale')
    assert.equal(await page.locator('[data-finding="SOC-D05"] [data-missing="both-sides"]').count(),1)
    assert.equal(await page.locator('[data-finding="SOC-D05"] button[data-role="spec"]').isDisabled(),true)
    assert.equal(await page.locator('[data-soc-candidate="C1"]').getAttribute('data-state'),'unexplored')
    assert.equal(await row.locator('[data-impact]').getAttribute('data-impact'),'2')
    assert.equal(await row.locator('button[data-side="ipB"][data-role="rtl"]').isDisabled(),true)
    await row.locator('button[data-side="ipA"][data-role="rtl"]').click()
    await row.locator('button[data-side="ipB"][data-role="spec"]').click()
    const sel=await page.evaluate(()=>window.__sel)
    assert.deepEqual(sel.map(s=>[s.findingId,s.side,s.role,s.anchorIds.join(),s.snapshot,s.profile]),
      [['SOC-D01','ipA','rtl','A2','S1','P1'],['SOC-D01','ipB','spec','B1','S1','P1']])
    console.log('soc consistency browser ok')
  }finally{
    if(browser)await browser.close()
    if(server)server.kill()
  }
}
run().catch(e=>{console.error(e);process.exit(1)})
