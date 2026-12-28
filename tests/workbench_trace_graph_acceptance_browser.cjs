/** docs/71 GUI-71-01..05 / GRAPH-D05,D06: real-browser check of the trace graph view (DOM + selection IDs). */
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
  const temp=await mkdtemp(join(tmpdir(),'sael-graph-'))
  let server,browser
  try{
    const project=join(temp,'fixture')
    await cp(join(root,'examples/sync_fifo'),project,{recursive:true,
      filter:p=>!['.sael-cache','.sael-workbench'].includes(p.split(/[\\/]/).at(-1))})
    server=spawn(process.env.AEL_PYTHON||'python',['-u','-c','import sys; from serve import run; run(sys.argv[1],0)',project],{cwd:root})
    const lines=createInterface({input:server.stdout})
    const url=await new Promise((ok,fail)=>{
      const t=setTimeout(()=>fail(Error('Server startup timed out')),30000)
      lines.on('line',l=>{const m=l.match(/http:\/\/127\.0\.0\.1:\d+\//);if(m){clearTimeout(t);ok(m[0])}})
    })
    browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox','--no-proxy-server']})
    for(const [w,h] of VIEWPORTS)for(const scheme of ['light','dark']){
      const page=await browser.newPage({viewport:{width:w,height:h},colorScheme:scheme})
      await page.goto(url)
      assert.ok(await page.locator('[data-trace-graph]').count()>0,'trace graph view is not present in the Workbench')
      await page.locator('#jump option[value="REQ-FIFO-003"]').waitFor({state:'attached'})
      await page.locator('#jump').selectOption('REQ-FIFO-003')
      await page.locator('[data-trace-graph-toggle]').click()
      await page.locator('[data-trace-graph] [data-node-id="REQ-FIFO-003"]').click()
      await page.locator('[data-trace-graph] [data-graph-expand]').click()
      await page.locator('[data-trace-graph-table] tr[data-trace-id]').first().waitFor()
      assert.ok(await page.locator('[data-trace-graph-table] tr[data-trace-id]').count()>0,'equivalent table has no edge rows')
      await page.close()
    }
  }finally{
    if(browser)await browser.close()
    if(server)server.kill()
    await rm(temp,{recursive:true,force:true})
  }
}
run().then(()=>console.log('trace graph acceptance browser ok'),e=>{console.error(e);process.exit(1)})
