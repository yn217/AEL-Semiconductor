/** docs/56 §9.4: pattern verdict with separate result/freshness columns, judged by DOM, selected id and click log. */
const assert=require('node:assert/strict')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')
const {spawn}=require('node:child_process')
const {createInterface}=require('node:readline')
const {resolve}=require('node:path')

const cp=(id,result,freshness,extra)=>({id,required:true,result,freshness,counted:result==='pass'&&freshness==='current'?'pass':null,mismatch:false,...extra})
const verdict=(snapshotId,profileId,status,checkpoints)=>({snapshotId,profileId,status,reason:'r',checkpoints})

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
      const m=await import('/verification-pattern-detail.mjs')
      window.selectLog=[];window.sourceLog=[]
      const cps=[{id:'A',required:true,result:'pass',freshness:'stale',counted:null,mismatch:false},
        {id:'B',required:true,result:'pass',freshness:'current',counted:'pass',mismatch:false,sourceAnchorRefs:['ANC-B']},
        {id:'C',required:true,result:'pass',freshness:'none',counted:null,mismatch:true}]
      const v=(s,p,status)=>({snapshotId:s,profileId:p,status,reason:'r',checkpoints:cps})
      for(const [id,data,ctx] of [['cur',v('S1','P1','incomplete'),{snapshot:'S1',profile:'P1'}],
        ['unk',v('S1','P1','unknown'),{snapshot:'S1',profile:'P1'}],
        ['oldsnap',v('S1','P1','pass'),{snapshot:'S2',profile:'P1'}],
        ['oldprof',v('S1','P1','pass'),{snapshot:'S1',profile:'P2'}],['none',null,{snapshot:'S1',profile:'P1'}]]){
        const host=document.createElement('div');host.id=id;document.body.append(host)
        m.renderPatternVerdict(host,data,ctx,sel=>window.selectLog.push([id,sel.id]),ref=>window.sourceLog.push(ref))
      }
    })
    assert.equal(await page.locator('#cur').getAttribute('data-state'),'current')
    assert.equal(await page.locator('#cur [data-role="verdict"]').getAttribute('data-value'),'incomplete')
    assert.equal(await page.locator('#cur [data-id="A"] [data-field="result"]').innerText(),'pass')
    assert.equal(await page.locator('#cur [data-id="A"] [data-field="freshness"]').innerText(),'stale')
    assert.match(await page.locator('#cur [data-id="A"] [data-field="counted"]').innerText(),/未判定/)
    assert.equal(await page.locator('#cur [data-id="A"] [data-field="counted"]').getAttribute('data-state'),'unknown')
    assert.equal(await page.locator('#cur [data-id="B"] [data-field="counted"]').innerText(),'pass')
    assert.equal(await page.locator('#cur [data-id="C"]').getAttribute('data-mismatch'),'true')
    assert.equal(await page.locator('#cur [data-id="C"] [data-field="result"]').getAttribute('data-state'),'stale')
    assert.equal(await page.locator('#unk [data-role="verdict"]').getAttribute('data-value'),'unknown')
    assert.equal(await page.locator('#unk [data-role="verdict"]').getAttribute('data-state'),'unknown')
    assert.match(await page.locator('#unk [data-role="verdict"]').innerText(),/^未判定/)
    await page.locator('#cur [data-id="B"]').click()
    await page.locator('#cur [data-id="A"]').click()
    assert.equal(await page.locator('#cur').getAttribute('data-selected'),'A')
    assert.equal(await page.locator('#cur [aria-selected="true"]').count(),1)
    assert.deepEqual(await page.evaluate(()=>window.selectLog),[['cur','B'],['cur','A']])
    await page.locator('#cur [data-id="B"] button').click()
    assert.deepEqual(await page.evaluate(()=>window.sourceLog),['ANC-B'])
    assert.equal(await page.locator('#oldsnap [data-id="B"] button').count(),0)
    for(const id of ['oldsnap','oldprof']){
      assert.equal(await page.locator('#'+id).getAttribute('data-state'),'stale')
      assert.equal(await page.locator(`#${id} [data-id="B"] [data-field="result"]`).getAttribute('data-state'),'stale')
      assert.equal(await page.locator(`#${id} [data-role="verdict"]`).getAttribute('data-state'),'stale')
    }
    assert.equal(await page.locator('#none [data-status="missing"]').count(),1)
    console.log('verification pattern detail browser ok')
  }finally{
    if(browser)await browser.close()
    if(server)server.kill()
  }
}
run().catch(e=>{console.error(e);process.exit(1)})
