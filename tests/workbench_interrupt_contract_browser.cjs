/** docs/45 §9.4: interrupt contract view, judged by DOM and selection log. Unknown/stale rules never show a value. */
const assert=require('node:assert/strict')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')
const {spawn}=require('node:child_process')
const {createInterface}=require('node:readline')
const {resolve}=require('node:path')

const item={id:'INT-1',snapshot:'S1',profile:'P1',sourceAnchorRefs:['A1'],rules:[
  {rule:'maskStage',state:'defined',value:'notify_gate',sourceAnchorRefs:['A1']},
  {rule:'clearSetPriority',state:'unknown',value:'hw_set',sourceAnchorRefs:[]},
  {rule:'polarity',state:'bogus',value:'high',sourceAnchorRefs:[]}],
  findings:[{code:'CLEAR_SET_PRIORITY_UNKNOWN',status:'unknown',sourceAnchorRefs:[]}]}
const stale={...item,id:'INT-2',snapshot:'OLD'}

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
    await page.evaluate(async ({item,stale})=>{
      const m=await import('/interrupt-contract.mjs')
      window.__sel=[]
      const mk=(id,payload)=>{const h=document.createElement('div');h.id=id;document.body.append(h)
        m.renderInterruptContract(h,payload,{snapshot:'S1',profile:'P1'},s=>window.__sel.push(s))}
      mk('ok',{status:'available',items:[item]})
      mk('none',{status:'unknown',items:[],reason:'no reviewed interrupt contract data'})
      mk('old',{status:'available',items:[stale]})
      const button=document.createElement('button');button.id='interrupt-probe';document.body.append(button)
      m.setupInterruptContract(button,{snapshot:{snapshotId:'S1',profileId:'P1'},
        request:async()=>({ok:true,json:async()=>({snapshotId:'S1',data:{status:'available',profile:'P1',
          items:[{...item,trace:[{cycle:1,rawEvent:1,observed:{mask:0,ack:0,pending:1,irq:1},expected:{},comparison:{}}]}]}})}),
        onAnchor:id=>{window.__anchor=id}})
    },{item,stale})
    const rule=n=>page.locator(`#ok div[data-rule="${n}"]`)
    assert.equal(await rule('maskStage').getAttribute('data-state'),'defined')
    assert.match(await rule('maskStage').innerText(),/notify_gate/)
    for(const n of ['clearSetPriority','polarity']){
      assert.equal(await rule(n).getAttribute('data-state'),'unknown')
      assert.match(await rule(n).innerText(),/未判定/)
      assert.doesNotMatch(await rule(n).innerText(),/hw_set|high/)
    }
    assert.match(await page.locator('#ok [data-finding="CLEAR_SET_PRIORITY_UNKNOWN"]').innerText(),/未判定.*根拠なし/)
    assert.match(await page.locator('#none [data-status="unknown"]').innerText(),/未判定/)
    assert.equal(await page.locator('#none [data-interrupt-item]').count(),0)
    const states=await page.locator('#old div[data-rule]').evaluateAll(n=>n.map(x=>x.dataset.state))
    assert.deepEqual(states,['stale','stale','stale'])
    assert.doesNotMatch(await page.locator('#old').innerText(),/notify_gate/)
    await rule('maskStage').locator('button').click()
    const sel=await page.evaluate(()=>window.__sel)
    assert.deepEqual(sel.map(s=>[s.id,s.rule,s.anchors.join(),s.snapshot,s.profile]),[['INT-1','maskStage','A1','S1','P1']])
    await page.locator('#interrupt-probe').click()
    const dialog=page.getByRole('dialog',{name:'割込み契約'})
    await dialog.getByLabel('割込みイベント波形').waitFor()
    await dialog.locator('[data-rule="maskStage"] button').click()
    await dialog.getByRole('button',{name:'原文 A1'}).click()
    assert.equal(await page.evaluate(()=>window.__anchor),'A1')
    console.log('interrupt contract browser ok')
  }finally{
    if(browser)await browser.close()
    if(server)server.kill()
  }
}
run().catch(e=>{console.error(e);process.exit(1)})
