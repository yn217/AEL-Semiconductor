/** docs/47 §9.4: power contract view, judged by DOM and selection log. Unknown/cycle/stale are never shown as confirmed values. */
const assert=require('node:assert/strict')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')
const {spawn}=require('node:child_process')
const {createInterface}=require('node:readline')
const {resolve}=require('node:path')

const view={snapshotId:'S1',profileId:'P1',
  domains:[{id:'D1',label:'CORE',colorIndex:0}],
  states:[
    {id:'ST1',domainId:'D1',domainLabel:'CORE',colorIndex:0,anchor:'A1',supplyStatus:'off',clockPolicy:'unknown',resetPolicy:'notApplicable'}],
  sequence:[
    {id:'SA',domainId:'D1',domainLabel:'CORE',colorIndex:0,action:'isolate',after:[],anchor:'A2',orderStatus:'ordered',orderNumber:1},
    {id:'SB',domainId:'D1',domainLabel:'CORE',colorIndex:0,action:'power_off',after:['SA'],anchor:null,orderStatus:'ordered',orderNumber:2},
    {id:'SC',domainId:'X',domainLabel:'unknown',colorIndex:null,action:'unknown',after:['SD'],anchor:null,orderStatus:'cycle',orderNumber:null},
    {id:'SD',domainId:'X',domainLabel:'unknown',colorIndex:null,action:'unknown',after:['SC'],anchor:null,orderStatus:'cycle',orderNumber:null}],
  evidence:[{id:'E1',kind:'upf',status:'current'},{id:'E2',kind:'upf',status:'stale'}],
  diagnostics:[{rule:'order-cycle',target:'SC,SD',message:'循環'}]}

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
    await page.evaluate(async view=>{
      const m=await import('/power-contract.mjs')
      window.__sel=[]
      const h=document.createElement('div');h.id='ok';document.body.append(h)
      m.renderPowerContract(h,view,{onSelect:r=>window.__sel.push(r.id)})
      const button=document.createElement('button');button.id='power-probe';document.body.append(button)
      m.setupPowerContract(button,{snapshot:{snapshotId:'S1',profileId:'P1'},
        request:async()=>({ok:true,json:async()=>({snapshotId:'S1',data:{status:'available',items:[{id:'PWR',view}]}})}),
        onAnchor:id=>{window.__anchor=id}})
    },view)
    const st=await page.locator('#ok tr[data-id="ST1"] td').allInnerTexts()
    assert.match(st[0],/■ CORE/)
    assert.equal(await page.locator('#ok tr[data-id="ST1"] td[data-status="unknown"]').count(),1)
    assert.match(st[3],/未定義/)
    assert.match(st[4],/対象外/)
    assert.doesNotMatch(st.join(' '),/stopped|asserted/)
    assert.equal(await page.locator('#ok tr[data-id="ST1"] td[data-domain-color="0"]').count(),1)
    const order=await page.locator('#ok table[data-table="sequence"] tbody tr').evaluateAll(n=>n.map(r=>r.dataset.id))
    assert.deepEqual(order.slice(0,2),['SA','SB'])
    const rowText=async id=>(await page.locator(`#ok table[data-table="sequence"] tr[data-id="${id}"] td`).allInnerTexts())
    assert.equal((await rowText('SA'))[0],'1')
    for(const id of ['SC','SD']){
      const t=await rowText(id)
      assert.equal(t[0],'-')
      assert.match(t[4],/循環/)
      assert.match(t[1],/未定義/)
      assert.equal(await page.locator(`#ok tr[data-id="${id}"] td[data-status="cycle"]`).count(),1)
    }
    assert.match(await page.locator('#ok [role="status"]').innerText(),/旧版の証跡 1 件は現行合格として扱いません/)
    assert.match(await page.locator('#ok > ul').innerText(),/order-cycle/)
    await page.locator('#ok tr[data-id="SA"]').click()
    assert.deepEqual(await page.evaluate(()=>window.__sel),['SA'])
    await page.locator('#power-probe').click()
    const dialog=page.getByRole('dialog',{name:'電力契約'})
    await dialog.locator('tr[data-id="ST1"]').click()
    await dialog.getByRole('button',{name:'原文 A1'}).click()
    assert.equal(await page.evaluate(()=>window.__anchor),'A1')

    console.log('power contract browser ok')
  }finally{
    if(browser)await browser.close()
    if(server)server.kill()
  }
}
run().catch(e=>{console.error(e);process.exit(1)})
