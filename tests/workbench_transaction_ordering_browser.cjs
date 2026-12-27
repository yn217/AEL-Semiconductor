const assert=require('node:assert/strict')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')
const {spawn}=require('node:child_process')
const {createInterface}=require('node:readline')
const {resolve}=require('node:path')
async function run(){
  const server=spawn(process.env.AEL_PYTHON||'python',['-u','-c','from serve import run; run(port=0)'],{cwd:resolve(__dirname,'..')})
  let browser
  try{
    const url=await new Promise((ok,fail)=>{
      const timer=setTimeout(()=>fail(Error('Server startup timed out')),30000)
      server.once('error',fail)
      createInterface({input:server.stdout}).on('line',line=>{
        const match=line.match(/http:\/\/127\.0\.0\.1:\d+\//)
        if(match){clearTimeout(timer);ok(match[0])}
      })
    })
    browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']})
    const page=await browser.newPage()
    await page.goto(url)
    await page.evaluate(async()=>{
      const {setupTransactionOrdering}=await import('/transaction-ordering-workbench.mjs')
      const button=document.createElement('button');button.id='ordering-probe';document.body.append(button)
      const result={snapshot:'S1',profile:'P1',instances:[{id:'A',transactionKey:'A#0.1',status:'done',events:[1,3]}],
        timeline:{A:[{seq:1,kind:'accept'},{seq:3,kind:'complete'}]},outstandingSet:[],
        outstanding:[{seq:1,count:1,known:true},{seq:3,count:0,known:true}],
        findings:[{kind:'same-id-order-violation',reason:'out of order',sourceAnchors:['A-RULE']}]}
      setupTransactionOrdering(button,{snapshot:{snapshotId:'S1',profileId:'P1'},
        request:async()=>({ok:true,json:async()=>({snapshotId:'S1',profileId:'P1',data:{status:'available',
          items:[{id:'C',profile:'P1',result,orderingRules:[{scope:'same-id',sourceAnchors:['A-RULE']}],
            comparison:{state:'unknown',match:[],coreOnly:[],reportOnly:[]}}]}})}),
        onAnchor:id=>{window.__anchor=id}})
    })
    await page.locator('#ordering-probe').click()
    const dialog=page.getByRole('dialog',{name:'Transaction Ordering'})
    await dialog.locator('[data-transaction="A#0.1"]').waitFor()
    assert.match(await dialog.locator('[data-transaction]').innerText(),/accept.*complete/s)
    assert.equal(await dialog.locator('[data-table="outstanding"] tr').count(),3)
    await dialog.locator('[data-findings] [data-anchor="A-RULE"]').click()
    assert.equal(await page.evaluate(()=>window.__anchor),'A-RULE')
    console.log('transaction ordering browser ok')
  }finally{if(browser)await browser.close();server.kill()}
}
run().catch(e=>{console.error(e);process.exitCode=1})
