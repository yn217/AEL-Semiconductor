/** docs/46 9.4 GUI/integration browser check. NOT executed in the authoring environment (no Playwright/Chromium).
 * Run against a SAEL server whose snapshot has Protection/FaultInjection records:
 *   node tests/workbench_ras_contract_browser.cjs
 * Judged by DOM and the API payload, never by images. */
const assert = require('node:assert/strict')
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright')
const {spawn} = require('node:child_process')
const {createInterface} = require('node:readline')
const {resolve} = require('node:path')

async function run() {
  let server
  const URL_BASE = process.env.AEL_WORKBENCH_URL || await new Promise((ok, fail) => {
    server = spawn(process.env.AEL_PYTHON || 'python', ['-u','-c','from serve import run; run(port=0)'], {cwd:resolve(__dirname,'..')})
    const timer = setTimeout(() => fail(Error('Server startup timed out')), 30000)
    server.once('error', fail)
    createInterface({input:server.stdout}).on('line', line => {
      const match = line.match(/http:\/\/127\.0\.0\.1:\d+\//)
      if (match) { clearTimeout(timer); ok(match[0]) }
    })
  })
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM_EXECUTABLE || undefined,
    args: process.env.CHROMIUM_EXECUTABLE ? ['--no-sandbox', '--disable-gpu'] : []})
  try {
    const page = await browser.newPage({viewport: {width: 1280, height: 720}})
    page.setDefaultTimeout(10000)
    const errors = []
    page.on('pageerror', e => errors.push(e.message))
    await page.goto(URL_BASE)
    await page.getByText('ファイル',{exact:true}).click()
    await page.getByRole('button', {name: 'RAS', exact: true}).click()
    const view = page.locator('#ras-view')
    await page.waitForFunction(() => document.querySelector('#ras-view').dataset.rasStale === 'false')
    const snapshot = await view.getAttribute('data-ras-version')
    const api = await (await page.request.get(new URL('/api/ras/' + snapshot, URL_BASE).href)).json()
    assert.equal(api.snapshotId, snapshot)

    // control and injection runs are separate sections matching the payload
    assert.equal(await view.locator('[data-ras-section="control"] table').count(), api.controls.length)
    assert.equal(await view.locator('[data-ras-section="injection"] table').count(), api.injections.length)

    // a row the API reports as unknown is never rendered as match/mismatch
    const unknownRows = api.injections.flatMap(i => i.rows.filter(r => r.status === 'unknown').map(r => r.aspect))
    assert.equal(await view.locator('tr[data-status="unknown"]').count(),
      api.controls.concat(api.injections).flatMap(i => i.rows).filter(r => r.status === 'unknown').length)
    for (const aspect of new Set(unknownRows)) {
      for (const text of await view.locator(`tr[data-aspect="${aspect}"][data-status="unknown"]`).allInnerTexts()) {
        assert.doesNotMatch(text, /(^|\s)一致$/)
      }
    }

    // stale runs (other snapshot/profile) are marked and all unknown
    assert.equal(await view.locator('table[data-stale="true"]').count(), api.injections.filter(i => i.stale).length)
    assert.equal(await view.locator('table[data-stale="true"] tr:not([data-status="unknown"])').count(), 0)

    // error response is shown, not hidden
    await page.route('**/api/ras/*', r => r.fulfill({status: 409, contentType: 'application/json', body: '{}'}))
    await view.locator('[data-ras-reload]').click()
    await page.waitForFunction(() => document.querySelector('#ras-view [data-ras-status]').textContent.includes('再読込'))
    assert.equal(await view.locator('tr[data-aspect]').count(), 0)
    assert.deepEqual(errors, [])
    console.log('PASS: RAS view separates control/injection, keeps unknown, marks stale, shows errors')
  } finally {
    await browser.close()
    server?.kill()
  }
}
run().catch(e => { console.error(e); process.exitCode = 1 })
