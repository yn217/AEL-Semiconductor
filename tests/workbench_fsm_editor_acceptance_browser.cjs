/** docs/73 browser acceptance. Requires a running Workbench and Playwright.
 * FSM responses use isolated records processed by the real Core read_view.
 * Other Workbench APIs remain connected to the running local project.
 */
const assert = require('node:assert/strict')
const {execFileSync} = require('node:child_process')
const path = require('node:path')
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright')
const url = process.env.AEL_WORKBENCH_URL || 'http://127.0.0.1:8765/'
const root = path.resolve(__dirname, '..')
const sizes = [[1280,720],[1920,1080],[2560,1440]]
const expectedIds = ['T1','T2','T3','T4']

async function prepare(page) {
  let payload
  await page.route('**/api/fsm/*', async route => {
    const response = await route.fetch()
    const original = await response.json()
    payload = JSON.parse(execFileSync(process.env.PYTHON || 'python',
      [path.join(__dirname,'fsm_editor_browser_fixture.py'),
        JSON.stringify([original.snapshotId,original.profileId])],
      {cwd:root,encoding:'utf8',env:{...process.env,PYTHONPATH:path.join(root,'src')}}))
    await route.fulfill({json:payload})
  })
  await page.goto(url)
  await page.getByRole('button',{name:'FSM',exact:true}).click()
  const view=page.locator('#fsm-view')
  await view.locator('[data-fsm-edge="T1"]').waitFor()
  return {view, payload:()=>payload}
}

const cases = {
  async 'GUI-73-01'(page) {
    const {view}=await prepare(page)
    const ids=()=>view.locator('[data-fsm-edge]').evaluateAll(n=>n.map(e=>e.dataset.fsmEdge))
    assert.deepEqual(await ids(),expectedIds)
    assert.match(await view.locator('[data-fsm-diagnostic="priority-missing"]').innerText(),/T2/)
    const digest=await view.locator('[data-fsm-digest]').getAttribute('data-fsm-digest')
    await view.locator('[data-fsm-move="S0"]').click()
    assert.deepEqual(await ids(),expectedIds)
    assert.equal(await view.locator('[data-fsm-digest]').getAttribute('data-fsm-digest'),digest)
  },
  async 'GUI-73-02'(page) {
    const {view,payload}=await prepare(page)
    let release
    const gate=new Promise(resolve=>{release=resolve})
    await page.route('**/api/fsm/*',async route=>{
      await gate
      await route.fulfill({json:{...payload(),snapshotId:'obsolete'}}).catch(()=>{})
    })
    await view.locator('[data-fsm-reload]').click()
    await page.unroute('**/api/fsm/*')
    await page.route('**/api/fsm/*',route=>route.fulfill({json:payload()}))
    await view.locator('[data-fsm-reload]').click()
    await page.waitForFunction(()=>document.querySelector('#fsm-view').dataset.fsmStale==='false')
    release()
    assert.equal(await view.getAttribute('data-fsm-version'),payload().snapshotId)
    await page.unroute('**/api/fsm/*')
    await page.route('**/api/fsm/*',route=>route.fulfill({json:{...payload(),snapshotId:'obsolete'}}))
    await view.locator('[data-fsm-reload]').click()
    await page.waitForFunction(()=>document.querySelector('[data-fsm-status]').textContent.includes('版が一致しない'))
    assert.equal(await view.getAttribute('data-fsm-version'),payload().snapshotId)
  },
  async 'GUI-73-03'(page) {
    const {view}=await prepare(page)
    await view.locator('[data-fsm-edge="T1"]').click()
    assert.equal(await view.locator('[data-fsm-edge="T1"]').getAttribute('aria-selected'),'true')
    await view.locator('[data-fsm-edge="T2"]').click()
    await view.locator('[data-fsm-back]').click()
    assert.equal(await view.locator('[data-fsm-edge="T1"]').getAttribute('aria-selected'),'true')
    await view.getByRole('button',{name:'原文比較',exact:true}).click()
    assert.ok(await view.getByRole('button',{name:'A2 を比較'}).count())
    await page.evaluate(()=>window.__fsmEvents=[])
    await page.evaluate(()=>window.addEventListener('sael:fsm-select',e=>window.__fsmEvents.push(e.detail)))
    await view.getByRole('button',{name:'RTLと比較'}).click()
    const event=await page.evaluate(()=>window.__fsmEvents.at(-1))
    assert.equal(event.id,'T1')
    assert.equal(event.targetKind,'rtl')
    assert.deepEqual(event.anchors,['A2'])
  },
  async 'GUI-73-04'(_,browser) {
    for(const [width,height] of sizes) for(const zoom of [1.25,1.5]) for(const colorScheme of ['light','dark']) {
      const context=await browser.newContext({viewport:{width,height},colorScheme})
      try {
        const page=await context.newPage()
        const {view}=await prepare(page)
        // CSS zoom exercises layout scaling. Browser chrome zoom requires a headed browser.
        await page.evaluate(z=>document.documentElement.style.zoom=String(z),zoom)
        await view.locator('[data-fsm-edge="T1"]').click()
        assert.equal(await view.locator('[data-fsm-edge="T1"]').getAttribute('aria-selected'),'true')
        const box=await view.boundingBox()
        assert.ok(box&&box.x>=0&&box.x+box.width<=width+1,JSON.stringify({width,height,zoom,colorScheme,box}))
      } finally { await context.close() }
    }
  },
  async 'GUI-73-05'(page) {
    const {view,payload}=await prepare(page)
    const ids=await view.locator('[data-fsm-edge]').evaluateAll(n=>n.map(e=>e.dataset.fsmEdge))
    assert.deepEqual(ids,expectedIds)
    assert.deepEqual(ids,payload().fsms[0].fsm.transitions.map(t=>t.id))
    await view.locator('[data-fsm-edge="T3"]').click()
    assert.equal(await view.locator('[data-fsm-edge="T3"]').getAttribute('aria-selected'),'true')
    assert.ok(await view.locator('svg [data-edge="T3"]').count())
  }
}

async function run(){
  const ids=process.argv[2]?[process.argv[2]]:Object.keys(cases)
  for(const id of ids) assert.ok(cases[id],'usage: GUI-73-01..05')
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']})
  try{
    for(const id of ids){
      const page=await browser.newPage({viewport:{width:1920,height:1080}})
      const errors=[]
      page.on('pageerror',e=>errors.push(e.message))
      try{await cases[id](page,browser);assert.deepEqual(errors,[]);console.log(id+': PASS')}
      finally{await page.close()}
    }
  }finally{await browser.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1})
