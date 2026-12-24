/** docs/75 GUI-75-01..05 browser acceptance. Judged by DOM / selected IDs / operation log, never images alone.
 *  The signal dependency viewer UI is not implemented yet (#475-#477), so each case fails until it exists. */
const assert = require('node:assert/strict')
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright')

const CASE = process.argv[2] || ''
const URL = process.env.AEL_WORKBENCH_URL || 'http://127.0.0.1:8765/'
const VIEWPORTS = [[1280,720],[1920,1080],[2560,1440]]

async function run(){
  assert.ok(/^GUI-75-0[1-5](-fault)?$/.test(CASE), 'usage: node ... GUI-75-0N[-fault]')
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM_EXECUTABLE||undefined, args:['--no-sandbox']})
  try{
    const page = await browser.newPage({viewport:{width:VIEWPORTS[0][0],height:VIEWPORTS[0][1]}})
    await page.goto(URL)
    const panel = page.locator('[data-signal-dataflow]')
    assert.ok(await panel.count() > 0, CASE+': signal dataflow viewer ([data-signal-dataflow]) is not implemented')
    const n = Number(CASE.slice(7,9)), fault = CASE.endsWith('-fault')
    if(n===1){
      const ids = await panel.locator('[data-endpoint-id]').evaluateAll(els=>els.map(e=>e.dataset.endpointId))
      assert.equal(new Set(ids).size, ids.length)
      if(!fault){
        assert.ok(ids.some(i=>i.includes('u0'))&&ids.some(i=>i.includes('u1')))
        assert.ok(await panel.locator('[data-guard-ref]').count()>0)
        assert.ok(await panel.locator('[data-slice]').count()>0)
      }
    }else if(n===2){
      await panel.locator('[data-action="stale-version"]').click()
      assert.equal(await panel.getAttribute('data-state'), 'stale')
    }else if(n===3){
      await panel.locator('[data-source-jump]').first().click()
      assert.ok(await page.locator('[data-selected-id]').count()>0)
    }else if(n===4){
      for(const [w,h] of VIEWPORTS){
        await page.setViewportSize({width:w,height:h})
        for(const theme of ['light','dark']){
          await page.evaluate(t=>document.documentElement.dataset.theme=t, theme)
          assert.ok(await panel.isVisible())
        }
      }
    }else{
      assert.ok(await panel.locator('[data-operation-log]').count()>0)
    }
    console.log(CASE+': PASS')
  }finally{await browser.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1})
