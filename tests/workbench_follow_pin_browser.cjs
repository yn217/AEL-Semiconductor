/** UIA-03 / AT-006: independent scrolling and pinned RTL comparison. */
const assert=require('node:assert/strict')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')
const {spawn}=require('node:child_process')
const {createInterface}=require('node:readline')
const {resolve}=require('node:path')

async function run(){
  let browser,server,lines
  try{
    let url=process.env.AEL_WORKBENCH_URL
    if(!url){
      server=spawn(process.env.AEL_PYTHON||'python',['-u','-c','from serve import run; run(port=0)'],
        {cwd:resolve(__dirname,'..')})
      lines=createInterface({input:server.stdout})
      url=await new Promise((ok,fail)=>{
        const timer=setTimeout(()=>fail(Error('Server startup timed out')),30000)
        server.once('error',fail);server.once('exit',code=>fail(Error('Server exited '+code)))
        lines.on('line',line=>{const m=line.match(/http:\/\/127\.0\.0\.1:\d+\//);if(m){clearTimeout(timer);ok(m[0])}})
      })
    }
    browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']})
    const page=await browser.newPage({viewport:{width:1280,height:720}})
    const errors=[]
    page.on('pageerror',e=>errors.push(e.message))
    await page.goto(url)
    await page.locator('#jump option[value="REQ-FIFO-003"]').waitFor({state:'attached'})
    await page.locator('#jump').selectOption('REQ-FIFO-003')
    await page.locator('#links button[data-id="ANC-RTL-WR-PTR"]').click()
    await page.locator('#rtl [data-linked="1"] mark').first().waitFor()
    await page.locator('#pin').click()
    const pinned=await page.locator('#rtl').evaluate(el=>({top:el.scrollTop,left:el.scrollLeft,text:el.textContent}))
    await page.locator('#jump').selectOption('REQ-FIFO-002')
    await page.waitForFunction(()=>document.querySelector('#status').textContent.startsWith('REQ-FIFO-002'))
    assert.deepEqual(await page.locator('#rtl').evaluate(el=>({top:el.scrollTop,left:el.scrollLeft,text:el.textContent})),pinned)
    await page.locator('#pin').click()
    if(!await page.locator('#follow').isVisible())await page.locator('#work-overflow summary').click()
    await page.locator('#follow').click()
    assert.equal(await page.locator('#follow').getAttribute('aria-pressed'),'false')
    // Explicit range navigation must leave automatic following disabled.
    await page.locator('#jump').selectOption('REQ-FIFO-003')
    await page.locator('[data-related-step="1"]').click()
    await page.waitForFunction(()=>document.querySelector('#rtl mark'))
    assert.equal(await page.locator('#follow').getAttribute('aria-pressed'),'false')
    await page.locator('#rtl').evaluate(el=>{el.scrollTop=120})
    const top=await page.locator('#rtl').evaluate(el=>el.scrollTop)
    assert.ok(top>0,'RTL pane must be independently scrollable')
    await page.locator('#jump').selectOption('REQ-FIFO-006')
    await page.waitForFunction(()=>document.querySelector('#status').textContent.startsWith('REQ-FIFO-006'))
    await page.waitForTimeout(250)
    assert.equal(await page.locator('#rtl').evaluate(el=>el.scrollTop),top)
    assert.deepEqual(errors,[])
    console.log('Pinned RTL and independent Follow-off scrolling: PASS')
  }finally{
    if(browser)await browser.close()
    lines?.close()
    if(server&&server.exitCode===null&&!server.killed)await new Promise(ok=>{server.once('exit',ok);server.kill()})
  }
}
run().catch(e=>{console.error(e);process.exitCode=1})
