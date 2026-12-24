/** docs/55 9.4 GUI browser check. NOT executed in the authoring environment (no Playwright/Chromium).
 * Run against a SAEL server whose snapshot has a UVM (.sv/.svh) artifact:
 *   node tests/workbench_uvm_environment_browser.cjs
 * Judged by DOM and the API payload, never by images. */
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
    await page.getByRole('button', {name: 'UVM環境', exact: true}).click()
    const view = page.locator('#uvm-environment-view')
    await page.waitForFunction(() => document.querySelector('#uvm-environment-view').dataset.ueStale === 'false')
    const snapshot = await view.getAttribute('data-ue-version')
    assert.match(snapshot, /^[a-f0-9]{64}$/)

    // static tab lists candidates only; actual type is never shown as a value
    const nodes = view.locator('[data-pane="static"] [data-node]')
    assert.ok(await nodes.count() > 0)
    await nodes.first().click()
    assert.match(await view.locator('[data-field="actual"]').innerText(), /未判定/)
    assert.match(await view.locator('[data-field="checkpoint"]').innerText(), /未判定/)

    // runtime tab without a run: unknown with reason, no components
    await view.locator('[data-tab="runtime"]').click()
    assert.match(await view.locator('[data-runtime-status]').innerText(), /未判定/)
    assert.equal(await view.locator('[data-pane="runtime"] [data-node]').count(), 0)

    // error response is shown, not hidden
    await page.route('**/api/uvm-environment/**', r => r.fulfill({status: 409, contentType: 'application/json', body: '{}'}))
    await view.locator('[data-ue-reload]').click()
    await page.waitForFunction(() => document.querySelector('#uvm-environment-view [data-ue-status]').textContent.includes('再読込'))
    assert.equal(await view.locator('[data-node]').count(), 0)
    assert.deepEqual(errors, [])
    console.log('PASS: UVM environment view separates static/runtime, keeps unknown, shows errors')
  } finally {
    await browser.close()
  }
}
run().catch(e => { console.error(e); process.exitCode = 1 })
