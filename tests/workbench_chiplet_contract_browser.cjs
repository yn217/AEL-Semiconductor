/** docs/53 9.2/9.4 Chiplet contract in the real Workbench: button -> /api/v1/chiplet-contract -> Core-judged links, lanes, logs.
 * Run against a SAEL server (AEL_WORKBENCH_URL) or let this script start one:
 *   node tests/workbench_chiplet_contract_browser.cjs
 * Judged by DOM data attributes, selected ID and the dialog operation log; images are not evidence. */
const assert = require('node:assert/strict')
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright')
const {spawn} = require('node:child_process')
const {createInterface} = require('node:readline')
const {resolve} = require('node:path')

async function run() {
  let browser, server
  try {
    let url = process.env.AEL_WORKBENCH_URL
    if (!url) {
      server = spawn(process.env.AEL_PYTHON || 'python', ['-u', '-c', 'from serve import run; run(port=0)'], {cwd: resolve(__dirname, '..')})
      const lines = createInterface({input: server.stdout})
      url = await new Promise((ok, fail) => {
        const timer = setTimeout(() => fail(Error('Server startup timed out')), 30000)
        server.once('error', fail)
        lines.on('line', l => { const m = l.match(/http:\/\/127\.0\.0\.1:\d+\//); if (m) { clearTimeout(timer); ok(m[0]) } })
      })
    }
    browser = await chromium.launch({executablePath: process.env.CHROMIUM_EXECUTABLE || undefined, args: ['--no-sandbox']})
    const page = await browser.newPage({viewport: {width: 1280, height: 720}})
    page.setDefaultTimeout(15000)
    const errors = []
    page.on('pageerror', e => errors.push(e.message))
    await page.goto(url)
    await page.locator('details.command-menu').filter({hasText:'Chiplet契約'}).locator('summary').click()
    await page.getByRole('button', {name: 'Chiplet契約', exact: true}).click()
    const view = page.locator('#chiplet-contract-view')
    const logLength = async () => JSON.parse(await view.getAttribute('data-cc-log')).length
    const act = async (locator) => {
      const n = await logLength()
      await locator.click()
      await page.waitForFunction(c => JSON.parse(document.querySelector('#chiplet-contract-view').dataset.ccLog).length > c, n)
    }
    const status = () => view.locator('[data-cc-status]').getAttribute('data-cc-status')

    await view.locator('[data-cc-target-profile]').fill('P-OTHER')
    await act(view.locator('[data-cc-load]'))
    assert.equal(await status(), 'profile_mismatch')
    assert.equal(await view.locator('[data-cc-link]').count(), 0)

    await view.locator('[data-cc-target-profile]').fill('P-CHIPLET-DEMO')
    await view.locator('[data-cc-target-snapshot]').fill('SNAP-OTHER')
    await act(view.locator('[data-cc-load]'))
    assert.equal(await status(), 'snapshot_mismatch')
    assert.equal(await view.locator('[data-cc-link]').count(), 0)

    await view.locator('[data-cc-target-snapshot]').fill('SNAP-CHIPLET-DEMO')
    await act(view.locator('[data-cc-load]'))
    assert.equal(await status(), 'ok')
    assert.equal(await view.locator('[data-cc-axis="L1/training_x_request"]').getAttribute('data-cc-axis-state'), 'registered')
    assert.equal(await view.locator('[data-cc-axis="L2/training_x_request"]').getAttribute('data-cc-axis-state'), 'unknown')
    const links = await view.locator('[data-cc-link]').evaluateAll(els => Object.fromEntries(els.map(e => [e.dataset.ccLink,
      [e.dataset.ccAccept, e.dataset.ccActive, e.dataset.ccDegraded, e.dataset.ccLaneTotal, e.dataset.ccMismatch]])))
    assert.deepEqual(links, {
      L1: ['false', 'true', 'true', '16', 'creditUnit'],
      L2: ['unknown', 'false', 'unknown', 'unknown', ''],
      L3: ['true', 'true', 'false', '4', '']})
    assert.match(await view.locator('[data-cc-link="L2"]').textContent(), /unknown/)
    const logs = await view.locator('[data-cc-log-row]').evaluateAll(els => els.map(e => [e.dataset.ccLogRow, e.dataset.ccLogResult]))
    assert.deepEqual(logs, [['1', 'match'], ['2', 'missing-right'], ['3', 'missing-left']])
    assert.equal(await view.locator('[data-cc-log-row="1"]').getAttribute('data-cc-log-left'), 'a')
    assert.equal(await view.locator('[data-cc-log-row="1"]').getAttribute('data-cc-log-right'), 'a')
    assert.equal(await view.locator('[data-cc-log-row="3"]').getAttribute('data-cc-log-left'), 'unknown')
    assert.match(await view.locator('[data-cc-contract="L1"] [data-cc-contract-field="creditUnit"]').textContent(), /4.*8/)
    const lanes = await view.locator('[data-cc-lanes="L1"] [data-cc-lane-status]').evaluateAll(els => els.map(e => [e.dataset.ccLane, e.dataset.ccLaneStatus]))
    assert.deepEqual(lanes, [['l0', 'ok'], ['l1', 'failed']])

    await act(view.locator('[data-cc-link="L1"]'))
    assert.equal(await view.getAttribute('data-cc-selected'), 'link:L1')
    assert.match(await view.locator('[data-cc-selected]').textContent(), /ANC-L1/)

    const log = JSON.parse(await view.getAttribute('data-cc-log'))
    assert.ok(log.every(e => !e.error))
    assert.deepEqual(errors, [])
    console.log('chiplet contract browser ok')
  } finally {
    if (browser) await browser.close()
    if (server) server.kill()
  }
}
run().catch(e => { console.error(e); process.exit(1) })
