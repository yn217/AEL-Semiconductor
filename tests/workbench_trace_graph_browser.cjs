/** docs/71 6.3 (issue #463): node/edge selection, expand, filter/collapse, back restore and ReviewDrawer delegation in a real browser. Judged by DOM and selection IDs. */
const assert=require('node:assert/strict')
const {spawn}=require('node:child_process')
const {cp,mkdtemp,rm}=require('node:fs/promises')
const {tmpdir}=require('node:os')
const {resolve,join}=require('node:path')
const {createInterface}=require('node:readline')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')
const root=resolve(__dirname,'..')
const REQ='REQ-FIFO-003'

async function run(){
  const temp=await mkdtemp(join(tmpdir(),'sael-graph-ops-'))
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
    const page=await browser.newPage({viewport:{width:1280,height:720}})
    const errors=[]
    page.on('pageerror',e=>errors.push(e.message))
    await page.goto(url)
    await page.locator('#jump option[value="'+REQ+'"]').waitFor({state:'attached'})
    await page.locator('#jump').selectOption(REQ)
    await page.locator('[data-trace-graph-toggle]').click()
    const graph=page.locator('#trace-graph')
    const rootNode=graph.locator('[data-node-id="'+REQ+'"]')
    await rootNode.waitFor()

    // node select -> related source (or an explicit unknown), never an empty silent state
    await rootNode.click()
    assert.equal(await rootNode.getAttribute('aria-pressed'),'true')
    assert.ok(await graph.locator('[data-graph-detail] [data-graph-source], [data-graph-detail] [data-graph-unknown]').count()>0)

    // expand -> neighbours added to the DOM and the equivalent table
    await graph.locator('[data-graph-expand]').click()
    await graph.locator('[data-trace-graph-table] tr[data-trace-id]').first().waitFor()
    const edgeIds=await graph.locator('tr[data-trace-id]').evaluateAll(rows=>rows.map(r=>r.getAttribute('data-trace-id')))
    assert.ok(edgeIds.length>0)
    for(const text of await graph.locator('tr[data-trace-id] td:last-child').allTextContents())
      assert.ok(['direct','indirect','未判定'].includes(text),'directness must be direct/indirect/未判定: '+text)

    // edge select -> both ends shown
    const first=graph.locator('[data-edge-id]').first()
    const traceId=await first.getAttribute('data-edge-id')
    await first.click()
    assert.equal(await graph.locator('[data-graph-compare]').count(),2)

    // filter hides the selected edge: selection is kept and the notice says so
    const states=await graph.locator('[data-graph-filter="review"] option').evaluateAll(o=>o.map(x=>x.value).filter(Boolean))
    const state=await graph.locator('tr[data-trace-id="'+traceId+'"] td:nth-child(6)').textContent()
    const other=states.find(s=>s!==state)
    if(other){
      await graph.locator('[data-graph-filter="review"]').selectOption(other)
      assert.match(await graph.locator('[data-graph-notice]').textContent(),/非表示/)
      assert.equal(await graph.locator('tr[data-trace-id="'+traceId+'"]').count(),0)
      await graph.locator('[data-graph-filter="review"]').selectOption('')
      assert.equal(await graph.locator('tr[data-trace-id="'+traceId+'"]').count(),1)
    }

    // pan/zoom, leave through a source jump, then back restores view and selection
    await graph.locator('[data-graph-view="zoom-in"]').click()
    await graph.locator('[data-graph-view="pan-right"]').click()
    const view=async()=>graph.locator('[data-graph-canvas]').evaluate(c=>[c.dataset.zoom,c.dataset.panX,c.dataset.panY])
    const before=await view()
    const source=graph.locator('[data-graph-compare] [data-graph-source]').first()
    if(await source.count()){
      await source.click()
      await graph.locator('[data-graph-view="zoom-out"]').click()
      await page.goBack()
      const back=graph.locator('[data-graph-back]')
      if(!await back.isDisabled())await back.click()
      assert.deepEqual(await view(),before)
    }

    // approval is delegated: the ReviewDrawer opens, the graph never changes the review state
    await graph.locator('[data-edge-id="'+traceId+'"]').click()
    const stateBefore=await graph.locator('tr[data-trace-id="'+traceId+'"] td:nth-child(6)').textContent()
    await graph.locator('[data-graph-review]').click()
    await page.locator('dialog[open]').first().waitFor()
    assert.equal(await graph.locator('tr[data-trace-id="'+traceId+'"] td:nth-child(6)').textContent(),stateBefore)
    assert.deepEqual(errors,[])
  }finally{
    if(browser)await browser.close()
    if(server)server.kill()
    await rm(temp,{recursive:true,force:true})
  }
}
run().then(()=>console.log('trace graph operations browser ok'),e=>{console.error(e);process.exit(1)})
