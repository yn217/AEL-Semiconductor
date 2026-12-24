/** docs/57 9.4: functional coverage GUI judged by DOM, selection log and request log (not images).
 *  The API is replaced by an in-page stub; the real route is covered by tests/test_functional_coverage_http.py. */
const assert=require('node:assert/strict')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')
const {spawn}=require('node:child_process')
const {createInterface}=require('node:readline')
const {resolve}=require('node:path')

async function scenario(page,name,body){
  await page.evaluate(async({name,body})=>{
    const m=await import('/features/coverage/functional-coverage.mjs')
    document.querySelector('#fc')?.remove()
    const host=document.createElement('div');host.id='fc';document.body.append(host)
    window.__log=[];window.__sel=[]
    const SNAP='s'.repeat(64)
    const fail=(status,message,details)=>Object.assign(Error(message),{status,details})
    const pin=(extra={})=>({snapshotId:SNAP,profileId:'P1',artifactId:'ART',contentHash:'h',definitionDigest:'d'.repeat(64),runId:'R1',runs:['R1'],...extra})
    const row=(binId,state,hit,kind='normal')=>({binId,parentRef:'X',kind,rangeSpec:'r-'+binId,atLeast:1,instanceRef:'u0',hitCount:hit,state,runId:hit===null?null:'R1'})
    const api=async(p,signal)=>{
      window.__log.push(JSON.parse(JSON.stringify(p)))
      if(name==='runs'&&!p.run)throw fail(409,'multiple runs: select one explicitly',{runs:['R1','R2']})
      if(name==='mismatch')return pin({snapshotId:'x'.repeat(64),covergroups:[],rejected:[]})
      if(name==='payload422')throw fail(422,'Invalid coverage payload')
      if(p.op==='groups')return pin({runId:p.run||'R1',covergroups:[{id:'CG',instances:name==='empty'?[]:['u0'],crossRefs:['X'],sampleEvent:'@(posedge clk)',iffRef:null}],rejected:name==='rejected'?[{binRef:'B',reason:'definition_digest_mismatch'}]:[]})
      if(p.op==='bins')return pin({table:{total:3,start:0,items:[row('B0','hit',2),row('B1','unknown',null),row('IG','zero',0,'ignore')]}})
      if(p.op==='denominator')return pin({denominator:{denominator:2,knownCovered:1,unmeasured:1,zero:0,belowGoal:0,percent:null,
        excluded:[{binId:'IG',kind:'ignore',hitCount:0}],illegalHits:[]}})
      if(p.op==='matrix'){
        await new Promise(r=>setTimeout(r,5));if(signal?.aborted)throw Object.assign(Error('aborted'),{name:'AbortError'})
        const cells=[]
        for(const r of [0,500,900])for(const c of [0,700])
          if(r>=p.row_start&&r<p.row_start+p.row_size&&c>=p.col_start&&c<p.col_start+p.col_size)
            cells.push({...row('C'+r+'_'+c,'hit',1),row:r,col:c})
        return pin({matrix:{crossId:'X',cells,totalCells:6,rowCount:1000,colCount:1000}})
      }
      if(p.op==='cell')return pin({cell:{...row(p.bin,p.bin==='B1'?'unknown':'hit',p.bin==='B1'?null:2),sampleEvent:'@(posedge clk)',iffRef:'rst_n',
        sourceAnchors:p.bin==='B1'?[]:['A-1'],sourceMissing:p.bin==='B1',profileId:'P1',snapshotId:SNAP}})
      throw fail(400,'bad op')
    }
    m.renderFunctionalCoverage(host,{snapshotId:SNAP,profileId:'P1',artifactId:'ART',fetchJson:api,onSelect:s=>window.__sel.push(s)})
  },{name,body})
}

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

    // normal: list, bin table, unknown shown as 未判定, denominator drill-down, windowed matrix, cell detail
    await scenario(page,'ok')
    await page.locator('[data-pin][data-profile="P1"][data-run="R1"]').waitFor()
    await page.locator('button[data-group="CG"][data-instance="u0"]').click()
    await page.locator('tr[data-bin="B1"]').waitFor()
    assert.equal(await page.locator('tr[data-bin="B1"]').getAttribute('data-state'),'unknown')
    assert.match(await page.locator('tr[data-bin="B1"]').innerText(),/未判定/)
    assert.doesNotMatch(await page.locator('tr[data-bin="B1"]').innerText(),/到達/)
    assert.match(await page.locator('[data-denominator-button]').innerText(),/達成率 未確定（未測定 1 件）/)
    assert.doesNotMatch(await page.locator('[data-denominator]').innerText(),/%/)
    assert.equal(await page.locator('[data-exclusions]').isHidden(),true)
    await page.locator('[data-denominator-button]').click()
    assert.equal(await page.locator('[data-excluded="IG"]').isVisible(),true)
    await page.locator('[data-matrix="X"] button[data-bin="C0_0"]').waitFor()
    assert.equal(await page.locator('[data-matrix="X"] button').count(),1)         // only the visible window is fetched/rendered
    const first=await page.evaluate(()=>window.__log.filter(p=>p.op==='matrix')[0])
    assert.ok(first.row_size<=200&&first.col_size<=200&&first.row_start===0)
    await page.locator('[data-matrix="X"]').evaluate(el=>{el.scrollTop=500*28;el.scrollLeft=700*28})
    await page.locator('[data-matrix="X"] button[data-bin="C500_700"]').waitFor()
    assert.equal(await page.locator('[data-matrix="X"] button[data-bin="C0_0"]').count(),0)
    const scrolled=await page.evaluate(()=>window.__log.filter(p=>p.op==='matrix').pop())
    assert.ok(scrolled.row_start>=499&&scrolled.col_start>=699)
    await page.locator('[data-matrix="X"] button[data-bin="C500_700"]').click()
    await page.locator('[data-detail][data-bin="C500_700"]').waitFor()
    for(const [f,re] of [['sampleEvent',/@\(posedge clk\)/],['iff',/rst_n/],['range',/r-C500_700/],['hit',/2/],['run',/R1/],['source',/A-1/]])
      assert.match(await page.locator(`[data-field="${f}"]`).innerText(),re)
    await page.locator('tr[data-bin="B1"]').click()
    await page.locator('[data-detail][data-bin="B1"]').waitFor()
    assert.equal(await page.locator('[data-field="source"]').getAttribute('data-missing'),'true')
    assert.match(await page.locator('[data-field="source"]').innerText(),/なし（未確認）/)
    assert.match(await page.locator('[data-field="hit"]').innerText(),/未判定/)
    assert.deepEqual(await page.evaluate(()=>window.__sel.map(s=>[s.binId,s.state,s.profileId])),
      [['C500_700','hit','P1'],['B1','unknown','P1']])

    // abnormal: several runs are not merged, other snapshot refused, invalid payload, empty, rejected
    await scenario(page,'runs')
    await page.locator('[data-run-choice] button',{hasText:'R2'}).click()
    await page.locator('[data-pin][data-run="R2"]').waitFor()
    assert.equal(await page.evaluate(()=>window.__log.pop().run),'R2')
    await scenario(page,'mismatch')
    await page.locator('[role=status]',{hasText:'一致しません'}).waitFor()
    assert.equal(await page.locator('button[data-group]').count(),0)
    await scenario(page,'payload422')
    await page.locator('[role=status][data-error="422"]').waitFor()
    assert.equal(await page.locator('button[data-group]').count(),0)
    await scenario(page,'empty')
    await page.locator('p[data-group="CG"]',{hasText:'未測定'}).waitFor()
    await scenario(page,'rejected')
    await page.locator('[role=status]',{hasText:'1 件の測定値は定義と一致せず除外'}).waitFor()
    console.log('functional coverage browser ok')
  }finally{
    if(browser)await browser.close()
    if(server)server.kill()
  }
}
run().catch(e=>{console.error(e);process.exit(1)})
