/** docs/62 9.3 FAIL analysis display in the real Workbench: button -> /api/v1/failure-analysis -> three separate columns.
 * Run against a SAEL server (AEL_WORKBENCH_URL) or let this script start one:
 *   node tests/workbench_failure_analysis_browser.cjs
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
    await page.locator('details').filter({has:page.locator('#failure-analysis-open')}).locator('summary').first().click()
    await page.getByRole('button', {name: 'FAIL原因解析', exact: true}).click()
    const view = page.locator('#failure-analysis-view')
    const logLength = async () => JSON.parse(await view.getAttribute('data-fa-log')).length
    const act = async (locator) => {
      const n = await logLength()
      await locator.click()
      await page.waitForFunction(c => JSON.parse(document.querySelector('#failure-analysis-view')?.dataset.faLog || '[]').length > c, n)
    }
    const status = () => view.locator('[data-fa-status]').getAttribute('data-fa-status')

    await view.locator('[data-fa-target-profile]').fill('P-OTHER')
    await act(view.locator('[data-fa-load]'))
    assert.equal(await status(), 'profile_mismatch')
    assert.equal(await view.locator('[data-fa-failure]').count(), 0)

    await view.locator('[data-fa-target-profile]').fill('')
    await view.locator('[data-fa-target-snapshot]').fill('SNAP-OTHER')
    await act(view.locator('[data-fa-load]'))
    assert.equal(await status(), 'snapshot_mismatch')
    assert.equal(await view.locator('[data-fa-candidate]').count(), 0)

    await view.locator('[data-fa-target-snapshot]').fill('')
    await act(view.locator('[data-fa-load]'))
    assert.equal(await status(), 'ok')

    const col = name => view.locator(`[data-fa-col="${name}"]`)
    assert.equal(await col('first').locator('[data-fa-first]').getAttribute('data-fa-first'), 'observed')
    assert.equal(await col('first').locator('[data-fa-first]').getAttribute('data-fa-first-time'), '50')
    assert.deepEqual(await col('reported').locator('[data-fa-failure]').evaluateAll(els => els.map(e => e.dataset.faFailure)), ['CP-SB', 'CP-NOTIME'])
    assert.match(await col('reported').locator('[data-fa-failure="CP-NOTIME"]').textContent(), /t=unknown/)
    await act(view.getByRole('button',{name:'次の FAIL'}))
    assert.match(await view.locator('[data-fa-comparison]').textContent(), /CP-SB/)
    await act(view.getByRole('button',{name:'次の FAIL'}))
    assert.match(await view.locator('[data-fa-comparison]').textContent(), /CP-NOTIME/)
    assert.equal(await view.getByRole('button',{name:'次の FAIL'}).isDisabled(), true)
    await act(view.getByRole('button',{name:'前の FAIL'}))
    assert.match(await view.locator('[data-fa-comparison]').textContent(), /CP-SB/)
    const cands = await col('candidates').locator('[data-fa-candidate]').evaluateAll(els => Object.fromEntries(els.map(e => [e.dataset.faCandidate, e.dataset.faState])))
    assert.deepEqual(cands, {C1: 'unreviewed', C2: 'insufficient_evidence', C3: 'confirmed'})
    assert.match(await col('candidates').locator('[data-fa-candidate="C1"]').textContent(), /仮説/)
    assert.match(await col('candidates').locator('[data-fa-candidate="C2"]').textContent(), /仮説/)
    assert.equal(await view.locator('[data-fa-prior="R1:CP-SB"]').count(), 1)
    assert.equal(await view.locator('[data-fa-range="90-110"]').count(), 1)
    assert.deepEqual(await view.locator('[data-fa-excluded]').evaluateAll(els => els.map(e => e.dataset.faExcluded).sort()), ['C-OLD', 'CP-OLD', 'M-OLD'])

    await act(col('candidates').locator('[data-fa-candidate="C2"]'))
    assert.equal(await view.getAttribute('data-fa-selected'), 'candidate:C2')

    const log = JSON.parse(await view.getAttribute('data-fa-log'))
    assert.ok(log.every(e => !e.error))
    assert.deepEqual(errors, [])
    console.log('failure analysis browser ok')
  } finally {
    if (browser) await browser.close()
    if (server) server.kill()
  }
}
run().catch(e => { console.error(e); process.exit(1) })
