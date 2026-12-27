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
      const m=await import('/configuration-contract.mjs')
      const button=document.createElement('button');button.id='config-probe';document.body.append(button)
      const snapshot={snapshotId:'b'.repeat(64),profileId:'P'}
      const result={status:'compared',base:{snapshotId:'a'.repeat(64)},target:{snapshotId:snapshot.snapshotId,profileId:'P'},
        parameters:[{path:'top',name:'DEPTH',change:'changed',base:1,target:3}],
        widths:[{path:'top',port:'ptr',change:'changed',baseWidth:1,targetWidth:2,baseType:'logic',targetType:'logic [1:0]'}],
        instances:{changed:[{path:'top.u',base:['A'],target:['B']}]},requirements:[],obligations:[],evidence:[]}
      const request=async path=>({ok:true,json:async()=>path.includes('findings')?
        {findings:[{kind:'parameter',name:'DEPTH',legalStatus:'unknown',anchorRefs:['A-DEPTH']}]}:result})
      m.setupConfigurationContract(button,{request,snapshot})
    })
    await page.locator('#config-probe').click()
    const dialog=page.getByRole('dialog',{name:'構成差分'})
    await dialog.locator('[data-base]').fill('a'.repeat(64))
    await dialog.locator('[data-run]').click()
    await dialog.locator('[data-kind="width"]').waitFor()
    assert.match(await dialog.locator('[data-kind="width"]').innerText(),/logic/)
    assert.equal(await dialog.locator('[data-kind="instance"][data-id="top.u"]').count(),1)
    await dialog.getByRole('button',{name:'原文 A-DEPTH'}).waitFor()
    await page.evaluate(()=>window.dispatchEvent(new CustomEvent('sael:anchor-jump',{detail:{id:'A-DEPTH'}})))
    assert.equal(await dialog.locator('[data-findings] [aria-current="true"]').count(),1)
    console.log('configuration contract browser ok')
  }finally{if(browser)await browser.close();server.kill()}
}
run().catch(e=>{console.error(e);process.exitCode=1})
