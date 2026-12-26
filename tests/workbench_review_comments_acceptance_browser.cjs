/** docs/76 GUI-76-02..05, COMM-D06: real browser against an isolated sync_fifo copy; judged by DOM, not images.
 *  Requires playwright. Fails while the Workbench has no review thread drawer (#479/#480 UI not wired). */
const assert=require('node:assert/strict')
const {spawn}=require('node:child_process')
const {cp,mkdtemp,rm}=require('node:fs/promises')
const {tmpdir}=require('node:os')
const {resolve,join}=require('node:path')
const {createInterface}=require('node:readline')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')
const root=resolve(__dirname,'..')
const VIEWPORTS=[[1280,720],[1920,1080],[2560,1440]]

async function run(){
  const temp=await mkdtemp(join(tmpdir(),'sael-comments-'))
  let server,browser,lines
  try{
    const project=join(temp,'fixture')
    await cp(join(root,'examples/sync_fifo'),project,{recursive:true,
      filter:p=>!['.sael-cache','.sael-workbench'].includes(p.split(/[\\/]/).at(-1))})
    server=spawn(process.env.AEL_PYTHON||'python',['-u','-c','import sys; from serve import run; run(sys.argv[1],0)',project],{cwd:root})
    lines=createInterface({input:server.stdout})
    const url=await new Promise((ok,fail)=>{
      const t=setTimeout(()=>fail(Error('Server startup timed out')),30000)
      lines.on('line',l=>{const m=l.match(/http:\/\/127\.0\.0\.1:\d+\//);if(m){clearTimeout(t);ok(m[0])}})
    })
    browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']})
    for(const [w,h] of VIEWPORTS)for(const zoom of [1,1.25,1.5])for(const scheme of ['light','dark']){
      const page=await browser.newPage({viewport:{width:Math.round(w/zoom),height:Math.round(h/zoom)},
        deviceScaleFactor:zoom,colorScheme:scheme})
      await page.goto(url)
      await page.locator('#jump option[value="REQ-FIFO-003"]').waitFor({state:'attached'})
      const drawer=page.locator('.review-thread-drawer')
      assert.ok(await drawer.count()>0,`no review thread drawer at ${w}x${h} ${scheme}`)
      const before=await page.evaluate(()=>[...document.querySelectorAll('[data-pane] , .pane')].map(e=>e.scrollTop))
      await page.locator('#review-thread-toggle').click()
      assert.equal(await page.locator('#review-thread-toggle').getAttribute('aria-expanded'),'true')
      await page.locator('#review-thread-toggle').click()
      assert.deepEqual(await page.evaluate(()=>[...document.querySelectorAll('[data-pane] , .pane')].map(e=>e.scrollTop)),before)
      await page.close()
    }
    console.log('review comments browser acceptance: PASS')
  }finally{
    if(browser)await browser.close()
    lines?.close()
    if(server&&server.exitCode===null&&!server.killed)await new Promise(ok=>{server.once('exit',ok);server.kill()})
    await rm(temp,{recursive:true,force:true})
  }
}
run().catch(e=>{console.error(e);process.exitCode=1})
