/** docs/77 GUI-77-01..05. Run with Node Playwright and Python installed.
 * The server and project copy are isolated for each run. Set
 * WORKSPACE_TRACE_DIR to retain Playwright operation traces.
 */
const assert=require('node:assert/strict')
const {spawn}=require('node:child_process')
const path=require('node:path')
const fs=require('node:fs')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')

async function fixture(){
  const child=spawn(process.env.PYTHON||'python',[ '-B',path.join(__dirname,'workspace_layout_fixture_server.py')],
    {cwd:path.resolve(__dirname,'..'),stdio:['pipe','pipe','pipe']})
  let output='',errors=''
  child.stderr.on('data',b=>errors+=b)
  const url=await new Promise((resolve,reject)=>{
    child.stdout.on('data',b=>{
      output+=b
      const match=output.match(/WORKSPACE_FIXTURE (http:\/\/127\.0\.0\.1:\d+\/)/)
      if(match)resolve(match[1])
    })
    child.on('exit',code=>reject(Error('Fixture exited '+code+': '+errors)))
  })
  return {url,close:()=>child.stdin.end('\n')}
}

async function main(){
  const server=await fixture()
  let browser
  try{
    browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']})
    async function pageFor(width,height,colorScheme,run,trace){
      const context=await browser.newContext({viewport:{width,height},colorScheme})
      try{
        if(trace)await context.tracing.start({screenshots:true,snapshots:true,sources:true})
        const page=await context.newPage(),errors=[]
        page.on('pageerror',e=>errors.push(e.message))
        await page.goto(server.url)
        await page.locator('#jump option[value="REQ-FIFO-003"]').waitFor({state:'attached'})
        await run(page)
        assert.deepEqual(errors,[])
        if(trace){
          const dir=process.env.WORKSPACE_TRACE_DIR
          if(dir)fs.mkdirSync(dir,{recursive:true})
          await context.tracing.stop(dir?{path:path.join(dir,'gui-77-05.zip')}:undefined)
        }
      }finally{await context.close()}
    }
    await pageFor(1280,720,'light',async page=>{
      assert.equal(await page.locator('#navigator-toggle').getAttribute('aria-expanded'),'false')
      const divider=page.locator('#workspace > input')
      await divider.focus();await divider.press('ArrowRight')
      const ratio=await divider.getAttribute('aria-valuenow')
      await page.waitForFunction(()=>Object.keys(localStorage).some(k=>k.startsWith('sael:workspace:v1:')))
      await page.reload()
      await page.waitForFunction(v=>document.querySelector('#workspace > input').getAttribute('aria-valuenow')===v,ratio)
      await page.evaluate(()=>{
        const key=Object.keys(localStorage).find(k=>k.startsWith('sael:workspace:v1:'))
        localStorage.setItem(key,'{broken')
      })
      await page.reload()
      await page.waitForFunction(()=>document.documentElement.dataset.workspaceState==='invalid')
    })
    await pageFor(1920,1080,'light',async page=>{
      // Hold a real snapshot-pinned API response across a selection change.
      let release
      const gate=new Promise(resolve=>{release=resolve})
      await page.route('**/api/fsm/*',async route=>{await gate;await route.continue()})
      const requested=page.waitForRequest('**/api/fsm/*')
      await page.evaluate(async()=>{
        const {createSelectionContext}=await import('/state/selection-context.mjs')
        const snapshot=document.documentElement.dataset.snapshotId
        const ctx=createSelectionContext({project:'P',revisionId:snapshot,profile:'default'})
        ctx.select('Requirement','OLD')
        const ticket=ctx.begin('source')
        window.__workspaceLate=fetch('/api/fsm/'+snapshot).then(r=>r.json()).then(data=>({
          accepted:ctx.finish(ticket,'ok',data),view:ctx.view('source')}))
        ctx.select('Requirement','NEW')
      })
      await requested;release()
      const result=await page.evaluate(()=>window.__workspaceLate)
      assert.deepEqual(result,{accepted:false,view:null})
      await page.locator('#jump').selectOption('REQ-FIFO-003')
      await page.locator('#links button[data-id]').first().click()
      await page.goBack()
      assert.equal(await page.locator('#jump').inputValue(),'REQ-FIFO-003')
    })
    for(const [width,height] of [[1280,720],[1920,1080],[2560,1440]])
      for(const scheme of ['light','dark'])for(const zoom of [1.25,1.5])
        await pageFor(width,height,scheme,async page=>{
          // CSS scaling covers layout reflow. Browser-chrome zoom remains a headed check.
          await page.evaluate(z=>document.documentElement.style.zoom=String(z),zoom)
          await page.locator('#jump').selectOption('REQ-FIFO-003')
          assert.equal(await page.locator('#jump').inputValue(),'REQ-FIFO-003')
          assert.ok((await page.locator('#workspace').boundingBox()).height>0)
        })
    await pageFor(1920,1080,'light',async page=>{
      await page.locator('#jump').selectOption('REQ-FIFO-002')
      assert.equal(await page.locator('#jump').inputValue(),'REQ-FIFO-002')
      assert.ok(await page.locator('#spec').isVisible())
      assert.ok(await page.locator('#workspace > input').count())
    },true)
    console.log('GUI-77-01..05: PASS')
  }finally{await browser?.close();server.close()}
}
main().catch(e=>{console.error(e);process.exitCode=1})
