/** docs/41 9.4 GUI/integration browser check. Not executed in the authoring environment (no Playwright/Chromium).
 * Run against a SAEL server whose snapshot has Fsm/State/Transition records:
 *   node tests/workbench_fsm_contract_browser.cjs
 * Judged by DOM, IDs and the API payload, never by images. */
const assert = require('node:assert/strict')
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright')
const URL_BASE = process.env.AEL_WORKBENCH_URL || 'http://127.0.0.1:8765/'

async function run() {
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM_EXECUTABLE || undefined,
    args: process.env.CHROMIUM_EXECUTABLE ? ['--no-sandbox', '--disable-gpu'] : []})
  try {
    const page = await browser.newPage({viewport: {width: 1280, height: 720}})
    page.setDefaultTimeout(10000)
    const errors = []
    page.on('pageerror', e => errors.push(e.message))
    await page.goto(URL_BASE)
    const open = async () => {
      await page.getByRole('button', {name: 'FSM', exact: true}).click()
      await page.locator('#fsm-view [data-fsm-edge]').first().waitFor()
    }
    await open()
    const view = page.locator('#fsm-view')
    const ids = () => view.locator('[data-fsm-edge]').evaluateAll(n => n.map(e => e.dataset.fsmEdge))
    const before = await ids()
    const digest = await view.locator('[data-fsm-digest]').first().getAttribute('data-fsm-digest')

    // payload matches the DOM, bound to the displayed snapshot
    const snapshot = await view.getAttribute('data-fsm-version')
    const api = await (await page.request.get(new URL('/api/fsm/' + snapshot, URL_BASE).href)).json()
    assert.equal(api.snapshotId, snapshot)
    assert.deepEqual([...before].sort(), api.fsms.flatMap(f => f.fsm.transitions.map(t => t.id)).sort())

    // layout change keeps IDs, semantic digest and unknown markers
    await view.locator('[data-fsm-move]').first().click()
    assert.deepEqual(await ids(), before)
    assert.equal(await view.locator('[data-fsm-digest]').first().getAttribute('data-fsm-digest'), digest)

    // a missing priority is shown as unknown, never as a number
    const unknownPriority = api.fsms.flatMap(f => f.fsm.transitions).filter(t => t.priority == null).map(t => t.id)
    for (const id of unknownPriority) assert.match(await view.locator(`[data-fsm-edge="${id}"]`).innerText(), /優先順位: 未判定/)
    for (const kind of ['reachability', 'guard-overlap']) {
      assert.equal(await view.locator(`[data-fsm-diagnostic="${kind}"]`).first().getAttribute('data-state'), 'unknown')
    }

    // late response: a delayed reload that is superseded never leaves a stale view marked fresh
    await page.route('**/api/fsm/*', async r => { await new Promise(x => setTimeout(x, 600)); await r.continue() })
    await view.locator('[data-fsm-reload]').click()
    assert.equal(await view.getAttribute('data-fsm-stale'), 'true')
    await view.locator('[data-fsm-reload]').click()
    await page.waitForFunction(() => document.querySelector('#fsm-view').dataset.fsmStale === 'false')
    assert.equal(await view.getAttribute('data-fsm-version'), snapshot)

    // error response is shown, not hidden
    await page.unroute('**/api/fsm/*')
    await page.route('**/api/fsm/*', r => r.fulfill({status: 409, contentType: 'application/json', body: '{}'}))
    await view.locator('[data-fsm-reload]').click()
    await page.waitForFunction(() => document.querySelector('#fsm-view [data-fsm-status]').textContent.includes('再読込'))
    assert.equal(await view.locator('[data-fsm-edge]').count(), 0)
    assert.deepEqual(errors, [])
    console.log('PASS: FSM view keeps IDs across layout change, shows unknown, rejects stale/failed responses')
  } finally {
    await browser.close()
  }
}
run().catch(e => { console.error(e); process.exitCode = 1 })
