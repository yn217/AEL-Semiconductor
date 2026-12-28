// docs/75 GUI-75-01..05. Real viewer and API, with an isolated authored RTL project.
// Fault cases exercise the same evidence checks with deliberately damaged input.
const assert=require('node:assert/strict')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')
const {spawn}=require('node:child_process')
const {mkdtempSync,rmSync}=require('node:fs')
const {tmpdir}=require('node:os')
const {resolve}=require('node:path')
const {createInterface}=require('node:readline')
const sizes=[[1280,720],[1920,1080],[2560,1440]]
const caseId=process.argv[2]||''

function endpointOracle(rows,a,b){
  assert.equal(a.signalRef,b.signalRef)
  assert.notEqual(a.instanceRef,b.instanceRef)
  assert.ok(rows.some(r=>r.startsWith(a.instanceRef+'.'+a.signalRef)))
  assert.ok(!rows.some(r=>r.startsWith(b.instanceRef+'.'+b.signalRef)))
}
function evidenceOracle(e){
  assert.ok(e.selected&&e.domState&&e.requests.length&&e.operations.length)
}
function sourceOracle(refs){assert.ok(refs.length>0&&refs.every(Boolean))}
function matrixOracle(cases){
  assert.equal(new Set(cases.map(c=>JSON.stringify(c))).size,18)
}
async function startFixture(){
  const dir=mkdtempSync(resolve(tmpdir(),'sael-signal-flow-'))
  const server=spawn(process.env.AEL_PYTHON||'python',['-u',resolve(__dirname,'signal_dataflow_browser_fixture.py'),resolve(dir,'project')],
    {cwd:resolve(__dirname,'..')})
  const lines=createInterface({input:server.stdout})
  let errors=''
  server.stderr.on('data',b=>{errors+=b.toString()})
  const close=async()=>{
    lines.close()
    if(server.exitCode===null&&!server.killed)await new Promise(ok=>{server.once('exit',ok);server.kill()})
    rmSync(dir,{recursive:true,force:true})
  }
  try{
    const url=await new Promise((ok,fail)=>{
      const timer=setTimeout(()=>fail(Error('Fixture startup timed out '+errors)),60000)
      server.once('error',fail);server.once('exit',code=>fail(Error('Fixture exited '+code+' '+errors)))
      lines.on('line',line=>{const m=line.match(/http:\/\/127\.0\.0\.1:\d+\//);if(m){clearTimeout(timer);ok(m[0])}})
    })
    return {url,close}
  }catch(error){await close();throw error}
}
async function run(){
  assert.match(caseId,/^GUI-75-0[1-5](-fault)?$/,'usage: node ... GUI-75-0N[-fault]')
  const n=Number(caseId.slice(7,9)),fault=caseId.endsWith('-fault')
  const fixture=await startFixture()
  let browser
  try{
    browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']})
    const page=await browser.newPage({viewport:{width:1920,height:1080}})
    page.setDefaultTimeout(60000)
    const requests=[],operations=[],errors=[],sourceResponses=[]
    page.on('response',r=>{if(r.url().includes('/api/v1/preview-position'))sourceResponses.push([r.status(),r.url()])})
    page.on('pageerror',e=>errors.push(e.message))
    page.on('request',r=>{
      const url=new URL(r.url())
      if(url.pathname.startsWith('/api/signal-dataflow/')&&url.searchParams.has('query'))
        requests.push(JSON.parse(url.searchParams.get('query')))
    })
    await page.goto(process.env.AEL_WORKBENCH_URL||fixture.url)
    const trigger=page.locator('button').filter({hasText:'信号・データフロー追跡'})
    await trigger.waitFor({state:'attached'})
    const overflow=page.locator('#work-overflow > summary')
    if(await overflow.isVisible())await overflow.click()
    await page.locator('details:has(#aux-toggle) > summary').click()
    await trigger.click()
    const dialog=page.getByRole('dialog',{name:'信号・データフロー追跡'})
    const select=dialog.getByLabel('対象信号'),panel=dialog.locator('[data-signal-dataflow]')
    await select.locator('option').first().waitFor({state:'attached'})
    const options=await select.locator('option').evaluateAll(es=>es.map(e=>({label:e.textContent,value:JSON.parse(e.value)})))
    const find=(label,signal)=>options.find(o=>o.value.label===label&&o.value.signalRef===signal)
    const a=find('top.u0','a'),b=find('top.u1','a'),y=find('top.u0','y')
    assert.ok(a&&b&&y,'fixture endpoints must be present')
    const choose=async ep=>{await select.selectOption(JSON.stringify(ep.value));operations.push('select '+ep.label)}
    async function trace(ep,direction='downstream',slice=null){
      await choose(ep)
      await dialog.getByLabel('追跡方向').selectOption(direction)
      await dialog.getByLabel('slice msb').fill(slice?String(slice[0]):'')
      await dialog.getByLabel('slice lsb').fill(slice?String(slice[1]):'')
      await dialog.getByLabel('制御依存').check()
      const response=page.waitForResponse(r=>{
        const u=new URL(r.url()),q=u.searchParams.get('query')
        return u.pathname.startsWith('/api/signal-dataflow/')&&q&&JSON.parse(q).instanceRef===ep.value.instanceRef&&
          JSON.parse(q).signalRef===ep.value.signalRef&&r.ok()
      })
      await dialog.getByRole('button',{name:'追跡',exact:true}).click()
      await response
      await page.waitForFunction(id=>[...document.querySelectorAll('[data-endpoint-id]')].some(e=>e.dataset.endpointId.startsWith(id+'.')),
        ep.value.instanceRef)
      operations.push('trace '+ep.label+' '+direction)
    }
    const rows=()=>panel.locator('[data-endpoint-id]').evaluateAll(es=>es.map(e=>e.dataset.endpointId))
    if(n===1){
      await trace(a,'downstream',[7,4])
      assert.deepEqual(requests.at(-1).selection,{kind:'packed_slice',msb:7,lsb:4})
      const ids=await rows()
      if(fault)assert.throws(()=>endpointOracle(ids.map(s=>s.replace(a.value.instanceRef,b.value.instanceRef)),a.value,b.value))
      else endpointOracle(ids,a.value,b.value)
      assert.ok(await panel.locator('[data-guard-ref]').count()>0)
      assert.match(await panel.locator('[data-guard-ref]').first().textContent(),/選択状態は未判定/)
      await trace(b,'downstream',[4,7])
      assert.deepEqual(requests.at(-1).selection,{kind:'packed_slice',msb:4,lsb:7})
      assert.ok((await rows()).some(s=>s.startsWith(b.value.instanceRef+'.a')))
    }else if(n===2){
      await trace(a)
      const original=await rows()
      if(fault){
        await page.route('**/api/signal-dataflow/**',async route=>{
          const q=new URL(route.request().url()).searchParams.get('query')
          if(!q)return route.continue()
          const response=await route.fetch(),body=await response.json()
          body.snapshotId='old-snapshot'
          await route.fulfill({response,json:body})
        })
        await choose(b)
        const response=page.waitForResponse(r=>r.url().includes('query=')&&r.ok())
        await dialog.getByRole('button',{name:'追跡',exact:true}).click()
        await response
        await page.waitForTimeout(300)
        assert.deepEqual(await rows(),original,'wrong-version response must not replace the view')
        await page.unroute('**/api/signal-dataflow/**')
        await trace(b)
      }else{
      let release,seen
      const gate=new Promise(ok=>release=ok), intercepted=new Promise(ok=>seen=ok)
      await page.route('**/api/signal-dataflow/**',async route=>{
        const q=new URL(route.request().url()).searchParams.get('query')
        if(!q)return route.continue()
        const query=JSON.parse(q)
        if(query.instanceRef!==a.value.instanceRef)return route.continue()
        const response=await route.fetch()
        seen();await gate
        await route.fulfill({response})
      })
      await choose(a)
      await dialog.getByRole('button',{name:'追跡',exact:true}).click()
      await intercepted
      await trace(b)
      release()
      await page.waitForTimeout(300)
      const latest=await rows()
      assert.ok(latest.some(s=>s.startsWith(b.value.instanceRef+'.a')))
      assert.ok(!latest.some(s=>s.startsWith(a.value.instanceRef+'.a')))
      assert.notDeepEqual(latest,original)
      }
    }else if(n===3){
      await trace(y,'upstream')
      const source=panel.locator('[data-source-jump]').first()
      await source.waitFor()
      const endpoint=panel.locator('[data-endpoint-id] button').first()
      await endpoint.click()
      await dialog.getByRole('button',{name:'前の経路へ'}).click()
      assert.ok(await panel.locator('[data-source-jump]').count())
      operations.push('trace endpoint','history back')
      if(fault){
        const sourceRefs=await panel.locator('[data-source-jump]').evaluateAll(es=>es.map(e=>e.dataset.sourceJump))
        sourceOracle(sourceRefs)
        assert.throws(()=>sourceOracle(sourceRefs.map(()=>'')))
      }else{
        sourceOracle(await panel.locator('[data-source-jump]').evaluateAll(es=>es.map(e=>e.dataset.sourceJump)))
        await source.click()
        try{await dialog.waitFor({state:'hidden',timeout:8000})}
        catch(error){throw Error('Source navigation failed: '+await dialog.locator('[role=status]').textContent()+' '+JSON.stringify(sourceResponses))}
        try{await page.waitForFunction(()=>!!document.querySelector('[data-source-line],.search-highlight'),null,{timeout:5000})}
        catch(error){throw Error('Source view did not render: '+JSON.stringify({
          url:page.url(),errors,body:await page.evaluate(()=>document.body?.innerText.slice(0,600))}))}
        operations.push('open source')
      }
    }else if(n===4){
      await trace(a)
      for(const [w,h] of sizes)for(const zoom of [1,1.25,1.5])for(const scheme of ['light','dark']){
        await page.setViewportSize({width:Math.round(w/zoom),height:Math.round(h/zoom)})
        await page.emulateMedia({colorScheme:scheme})
        assert.ok(await dialog.isVisible()&&await panel.isVisible())
        assert.ok(await select.isVisible())
        const bounds=await dialog.boundingBox()
        assert.ok(bounds.width<=Math.round(w/zoom)+1&&bounds.height<=Math.round(h/zoom)+1)
        operations.push(['layout',w,h,zoom,scheme])
      }
      const matrix=operations.filter(Array.isArray)
      matrixOracle(matrix)
      if(fault)assert.throws(()=>matrixOracle(matrix.slice(1)))
    }else{
      await trace(a)
      const pathSelect=dialog.locator('select[aria-label="強調する依存経路"]')
      await pathSelect.locator('option').nth(1).waitFor({state:'attached'})
      await pathSelect.selectOption({index:1})
      const evidence={selected:await pathSelect.inputValue(),domState:await panel.getAttribute('data-state'),
        requests,operations,log:await panel.locator('[data-operation-log] li').allTextContents()}
      assert.ok(evidence.log.length)
      if(fault)assert.throws(()=>evidenceOracle({screenshot:'only.png'}))
      else evidenceOracle(evidence)
    }
    assert.deepEqual(errors,[])
    console.log(caseId+': PASS '+JSON.stringify({operations:operations.length,requests:requests.length}))
  }finally{if(browser)await browser.close();await fixture.close()}
}
run().catch(error=>{console.error(error);process.exitCode=1})
