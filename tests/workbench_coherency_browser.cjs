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
    const page=await browser.newPage();await page.goto(url)
    await page.evaluate(async()=>{
      const {setupCoherency}=await import('/coherency-contract.mjs')
      const button=document.createElement('button');button.id='co-probe';document.body.append(button)
      const data={snapshotId:'S1',profileId:'P1',status:'ok',
        lines:[{lineRef:'L1',rows:[{recordId:'R1',agentRef:'A',status:'observed',state:'S',sourceAnchorRefs:['A-RTL','A-SPEC']}]}],
        timeline:[{agentRef:'A',ordered:[{recordId:'OP',time:1,kind:'read',lineRef:'L1',sourceAnchorRefs:['A-PAT']}],unordered:[]}],
        litmus:[],analysis:{reason:'model not stated'}}
      setupCoherency(button,{snapshot:{snapshotId:'S1',profileId:'P1'},request:async()=>({ok:true,json:async()=>data}),
        jump:id=>{window.__anchor=id}})
    })
    await page.locator('#co-probe').click()
    let dialog=page.getByRole('dialog',{name:'コヒーレンシ'})
    await dialog.locator('[data-anchor="A-RTL"]').click()
    assert.equal(await page.evaluate(()=>window.__anchor),'A-RTL')
    await page.locator('#co-probe').click()
    dialog=page.getByRole('dialog',{name:'コヒーレンシ'})
    await dialog.locator('[data-reference-id="R1"][aria-current="true"]').waitFor()
    await dialog.locator('[data-anchor="A-PAT"]').click()
    assert.equal(await page.evaluate(()=>window.__anchor),'A-PAT')
    console.log('coherency browser ok')
  }finally{if(browser)await browser.close();server.kill()}
}
run().catch(e=>{console.error(e);process.exitCode=1})
