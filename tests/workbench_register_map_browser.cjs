/** docs/37 8.4 register map in the real Workbench: button -> /api/v1/register-map -> address table, MSB-left band, field, RTL/spec compare.
 * Run against a SAEL server (AEL_WORKBENCH_URL) or let this script start one:
 *   node tests/workbench_register_map_browser.cjs
 * Judged by DOM data attributes and the dialog operation log; images are not evidence. */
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
    await page.getByRole('button', {name: 'レジスタマップ', exact: true}).click()
    const view = page.locator('#register-map-view')
    const logLength = async () => JSON.parse(await view.getAttribute('data-rm-log')).length
    const act = async (locator) => {
      const n = await logLength()
      await locator.click()
      await page.waitForFunction(c => JSON.parse(document.querySelector('#register-map-view').dataset.rmLog).length > c, n)
    }

    // profile mismatch: reported, no rows
    await view.locator('[data-rm-target]').fill('P-OTHER')
    await act(view.locator('[data-rm-load]'))
    assert.equal(await view.locator('[data-rm-status]').getAttribute('data-rm-status'), 'profile_mismatch')
    assert.equal(await view.locator('[data-rm-row]').count(), 0)

    // matching profile: address table
    await view.locator('[data-rm-target]').fill('P-REGMAP-DEMO')
    await act(view.locator('[data-rm-load]'))
    assert.equal(await view.locator('[data-rm-status]').getAttribute('data-rm-status'), 'ok')
    const addresses = await view.locator('[data-rm-row]').evaluateAll(els => els.map(e => e.dataset.rmAddress))
    assert.deepEqual(addresses, ['0x1000', '0x1010', '0x1014'])

    // register: MSB-left band, unspecified bits stay unspecified, mirror/actual apart
    await act(view.locator('[data-rm-row="R-CTRL"]'))
    const cells = await view.locator('[data-rm-cell]').evaluateAll(els => els.map(e => [e.dataset.rmCell, +e.dataset.rmMsb, +e.dataset.rmLsb]))
    assert.deepEqual(cells, [['unspecified', 31, 6], ['field', 5, 4], ['unspecified', 3, 1], ['field', 0, 0]])
    const values = view.locator('[data-rm-values]')
    assert.equal(await values.getAttribute('data-rm-mirror'), '0x1')
    assert.equal(await values.getAttribute('data-rm-actual'), 'unknown')
    assert.ok(await view.locator('[data-rm-finding="RESET_UNKNOWN"]').count() > 0)

    // field -> compare spec (left) with RTL (right): both are linked artifacts
    await act(view.locator('[data-rm-field="ENABLE"]'))
    await act(view.locator('[data-rm-run]'))
    assert.equal(await view.locator('[data-rm-left-pane]').getAttribute('data-rm-state'), 'loaded')
    assert.equal(await view.locator('[data-rm-right-pane]').getAttribute('data-rm-state'), 'loaded')
    assert.ok((await view.locator('[data-rm-left-pane]').textContent()).length > 0)
    assert.notEqual(await view.locator('[data-rm-left-pane]').textContent(), await view.locator('[data-rm-right-pane]').textContent())

    // RAL is not linked: unknown, never filled in
    await view.locator('[data-rm-left]').selectOption('ral')
    await act(view.locator('[data-rm-run]'))
    assert.equal(await view.locator('[data-rm-left-pane]').getAttribute('data-rm-state'), 'unknown')

    // STATUS: mirror and actual differ and are shown separately
    await act(view.locator('[data-rm-row="R-STATUS"][data-rm-index="1"]'))
    assert.equal(await values.getAttribute('data-rm-mirror'), '0x1')
    assert.equal(await values.getAttribute('data-rm-actual'), '0x0')

    // dec radix changes display only
    await view.locator('[data-rm-radix]').selectOption('dec')
    await act(view.locator('[data-rm-load]'))
    assert.equal(await view.locator('[data-rm-row]').first().getAttribute('data-rm-address'), '4096')

    const log = JSON.parse(await view.getAttribute('data-rm-log'))
    assert.ok(log.every(e => !e.error))
    assert.deepEqual(errors, [])
    console.log('register map browser ok')
  } finally {
    if (browser) await browser.close()
    if (server) server.kill()
  }
}
run().catch(e => { console.error(e); process.exit(1) })
