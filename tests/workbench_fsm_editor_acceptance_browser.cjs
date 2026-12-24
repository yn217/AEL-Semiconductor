/** Browser acceptance for docs/73 GUI-73-01..05. Usage: node this.cjs GUI-73-0N. Judged by DOM and selected IDs, never by images. */
const assert = require('node:assert/strict')
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright')

const URL = process.env.AEL_WORKBENCH_URL || 'http://127.0.0.1:8765/'
const SIZES = [[1280, 720], [1920, 1080], [2560, 1440]]

async function openFsm(page) {
  await page.goto(URL)
  await page.locator('#fsm-view').waitFor({state: 'visible', timeout: 5000})
  await page.locator('#fsm-view [data-fsm-edge]').first().waitFor({timeout: 5000})
}

const cases = {
  async 'GUI-73-01'(page) {
    await openFsm(page)
    const before = await page.locator('#fsm-view [data-fsm-edge]').evaluateAll(n => n.map(e => e.dataset.fsmEdge))
    assert.ok(await page.locator('#fsm-view [data-fsm-diagnostic="priority-missing"]').count() > 0)
    await page.locator('#fsm-view [data-fsm-state]').first().dragTo(page.locator('#fsm-view'), {targetPosition: {x: 200, y: 200}})
    const after = await page.locator('#fsm-view [data-fsm-edge]').evaluateAll(n => n.map(e => e.dataset.fsmEdge))
    assert.deepEqual(after, before)
  },
  async 'GUI-73-02'(page) {
    await openFsm(page)
    await page.route('**/api/**/fsm*', async r => { await new Promise(x => setTimeout(x, 500)); await r.continue() })
    await page.locator('#fsm-view [data-fsm-reload]').click()
    await page.locator('#fsm-view [data-fsm-version-change]').click()
    await page.waitForTimeout(800)
    assert.equal(await page.locator('#fsm-view [data-fsm-stale="true"]').count(), 0)
    assert.equal(await page.locator('#fsm-view').getAttribute('data-fsm-version'), await page.locator('#version').inputValue())
  },
  async 'GUI-73-03'(page) {
    await openFsm(page)
    await page.locator('#fsm-view [data-fsm-edge]').first().click()
    assert.ok(await page.locator('#spec [data-selected="true"], #spec .selected').count() > 0)
    assert.ok(await page.locator('#rtl [data-selected="true"], #rtl .selected').count() > 0)
    await page.locator('#spec .selected').first().click()
    assert.ok(await page.locator('#fsm-view [data-fsm-edge][aria-selected="true"]').count() > 0)
    await page.goBack()
    assert.ok(await page.locator('#fsm-view [data-fsm-edge][aria-selected="true"]').count() > 0)
  },
  async 'GUI-73-04'(page, browser) {
    for (const [w, h] of SIZES) for (const scale of [1.25, 1.5]) for (const scheme of ['light', 'dark']) {
      const ctx = await browser.newContext({viewport: {width: w, height: h}, deviceScaleFactor: scale, colorScheme: scheme})
      const p = await ctx.newPage()
      await openFsm(p)
      await p.locator('#fsm-view [data-fsm-edge]').first().click()
      const box = await p.locator('#fsm-view').boundingBox()
      assert.ok(box && box.x >= 0 && box.x + box.width <= w, `${w}x${h}@${scale}/${scheme}`)
      assert.ok(await p.locator('#fsm-view [data-fsm-edge][aria-selected="true"]').count() > 0)
      await ctx.close()
    }
  },
  async 'GUI-73-05'(page) {
    await openFsm(page)
    const ids = await page.locator('#fsm-view [data-fsm-edge]').evaluateAll(n => n.map(e => e.dataset.fsmEdge))
    const api = await (await page.request.get(new URL('/api/fsm', URL).href)).json()
    assert.deepEqual(ids.sort(), api.transitions.map(t => t.id).sort())
  },
}

async function run() {
  const id = process.argv[2]
  assert.ok(cases[id], 'usage: GUI-73-01..05')
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM_EXECUTABLE || undefined, args: ['--no-sandbox']})
  try {
    const page = await browser.newPage({viewport: {width: 1920, height: 1080}})
    const errors = []
    page.on('pageerror', e => errors.push(e.message))
    await cases[id](page, browser)
    assert.deepEqual(errors, [])
    console.log(id + ': PASS')
  } finally { await browser.close() }
}
run().catch(e => { console.error(e); process.exitCode = 1 })
