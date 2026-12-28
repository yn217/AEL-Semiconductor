// Focused live-viewer check for the panel, using an isolated project.
const assert=require('node:assert/strict')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')
const {spawn,execFileSync}=require('node:child_process')
const {mkdtempSync,rmSync,mkdirSync}=require('node:fs')
const {tmpdir}=require('node:os')
const {resolve}=require('node:path')
const {createInterface}=require('node:readline')

async function run(){
  const root=resolve(__dirname,'..'), temp=mkdtempSync(resolve(tmpdir(),'sael-pane-check-'))
  let server,browser,lines
  try{
    const project=resolve(temp,'project'),python=process.env.AEL_PYTHON||'python'
    execFileSync(python,[resolve(__dirname,'multi_file_fixture.py'),project],{cwd:root})
    server=spawn(python,['-u','-c','import os; from serve import run; run(project=os.environ["AEL_FIXTURE"],port=0)'],
      {cwd:root,env:{...process.env,AEL_FIXTURE:project}})
    lines=createInterface({input:server.stdout})
    const url=await new Promise((ok,fail)=>{
      const timer=setTimeout(()=>fail(Error('Server startup timed out')),30000)
      server.once('error',fail);server.once('exit',code=>fail(Error('Server exited '+code)))
      lines.on('line',line=>{const m=line.match(/http:\/\/127\.0\.0\.1:\d+\//);if(m){clearTimeout(timer);ok(m[0])}})
    })
    browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']})
    const page=await browser.newPage({viewport:{width:1920,height:1080},colorScheme:'light'})
    page.setDefaultTimeout(10000)
    const errors=[],ops=[]
    page.on('pageerror',e=>errors.push(e.message))
    await page.goto(url)
    await page.locator('#jump option[value="REQ-FIFO-003"]').waitFor({state:'attached'})
    const initial=await page.locator('#jump').inputValue()
    await page.locator('#jump').selectOption('REQ-FIFO-003')
    await page.waitForFunction(()=>document.querySelector('#status').textContent.startsWith('REQ-FIFO-003'))
    const overflow=page.locator('#work-overflow > summary')
    if(await overflow.isVisible())await overflow.click()
    await page.locator('details.command-menu:has(#multi-pane-panel) > summary').click()
    const action=(name,pane)=>page.locator((pane?'[data-mp-pane="'+pane+'"] ':'')+'[data-mp-action="'+name+'"]')
    const click=async(name,pane)=>{await action(name,pane).click();ops.push([name,pane||null])}
    async function evidence(scheme){
      if(!process.env.AEL_PANE_EVIDENCE)return
      const dir=resolve(process.env.AEL_PANE_EVIDENCE)
      mkdirSync(dir,{recursive:true})
      await page.screenshot({path:resolve(dir,'multi-pane-'+scheme+'.png')})
    }
    if(initial!=='REQ-FIFO-003'&&await action('back').isEnabled()){
      await click('back')
      await page.waitForFunction(id=>document.querySelector('#jump').value===id,initial)
      await click('forward')
      await page.waitForFunction(()=>document.querySelector('#jump').value==='REQ-FIFO-003')
    }
    await click('pin','R')
    assert.equal(await action('pin','R').getAttribute('aria-pressed'),'true')
    await click('pin','R')
    assert.equal(await action('pin','R').getAttribute('aria-pressed'),'false')
    await click('follow','R')
    assert.equal(await page.locator('#follow').getAttribute('aria-pressed'),'false')
    await click('follow','R')
    await click('swap')
    assert.equal(await page.locator('#workspace').evaluate(el=>el.classList.contains('swapped')),true)
    await click('swap')
    await click('maximize','L')
    assert.equal(await page.locator('#spec').isVisible(),true)
    assert.equal(await page.locator('#rtl').isVisible(),false)
    await click('restore')
    assert.equal(await page.locator('#rtl').isVisible(),true)
    if(await action('three').isEnabled()){
      await click('three')
      assert.equal(await page.locator('#compare-patterns').isVisible(),true)
      await evidence('light')
      await page.emulateMedia({colorScheme:'dark'})
      await evidence('dark')
      await page.setViewportSize({width:1000,height:800})
      await page.waitForFunction(()=>!document.querySelector('#workspace').classList.contains('three-pane'))
      ops.push(['resize','two'])
    }
    assert.equal(await page.locator('#jump').inputValue(),'REQ-FIFO-003')
    assert.deepEqual(errors,[])
    console.log(JSON.stringify({selected:'REQ-FIFO-003',operations:ops}))
  }finally{
    if(browser)await browser.close()
    lines?.close()
    if(server&&server.exitCode===null&&!server.killed)await new Promise(ok=>{server.once('exit',ok);server.kill()})
    rmSync(temp,{recursive:true,force:true})
  }
}
run().catch(e=>{console.error(e);process.exitCode=1})
