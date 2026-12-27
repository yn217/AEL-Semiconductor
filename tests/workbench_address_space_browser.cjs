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
      const {setupAddressSpace}=await import('/address-space.mjs')
      const button=document.createElement('button');button.id='address-probe';document.body.append(button)
      const data={snapshotId:'S1',profileId:'P1',status:'ok',findings:[],
        spaces:[{id:'SP',status:'ok',regions:[],accesses:[],overlaps:[{regions:['R1','R2'],kind:'overlap',
          start:0,end:4,decodeWinner:'unknown',aliasVerdict:'unknown',sourceAnchorRefs:['A-SPEC'],
          evidence:[{decodeAnchor:'A-RTL1'},{decodeAnchor:'A-RTL2',errorSpecAnchor:'A-ERROR'}]}]}]}
      setupAddressSpace(button,{snapshot:{snapshotId:'S1',profileId:'P1'},
        request:async()=>({ok:true,json:async()=>data}),jump:(id,kind)=>{window.__jump=[id,kind]}})
    })
    await page.locator('#address-probe').click()
    const dialog=page.getByRole('dialog',{name:'アドレス空間'})
    await dialog.locator('[data-evidence-index="1"] [data-anchor="A-RTL2"]').click()
    assert.deepEqual(await page.evaluate(()=>window.__jump),['A-RTL2','decodeRtl'])
    assert.equal(await dialog.isVisible(),false)
    console.log('address space browser ok')
  }finally{if(browser)await browser.close();server.kill()}
}
run().catch(e=>{console.error(e);process.exitCode=1})
