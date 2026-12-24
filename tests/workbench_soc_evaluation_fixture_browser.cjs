/** docs/99 8.4 operation scenarios in the real Workbench: button -> /api/v1/soc-evaluation -> evaluator.
 * Run against a SAEL server (AEL_WORKBENCH_URL) or let this script start one:
 *   node tests/workbench_soc_evaluation_fixture_browser.cjs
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
    await page.getByRole('button', {name: 'SoC評価', exact: true}).click()
    const view = page.locator('#soc-evaluation-view')
    const kind = view.locator('[data-soc-kind]')
    const evaluate = async (k, {target = '', version = ''} = {}) => {
      await kind.selectOption(k)
      await view.locator('[data-soc-target]').fill(target)
      await view.locator('[data-soc-version]').fill(version)
      const n = JSON.parse(await view.getAttribute('data-soc-log')).length
      await view.locator('[data-soc-run]').click()
      await page.waitForFunction(count => JSON.parse(document.querySelector('#soc-evaluation-view').dataset.socLog).length > count, n)
      const section = view.locator('[data-soc-scenario]')
      return {status: await section.getAttribute('data-soc-status'), diag: await section.getAttribute('data-soc-diagnostics')}
    }

    // recorded fixture has no pattern/waveform and its checkers are not_implemented: unknown, never ok
    assert.deepEqual(await evaluate('requirement-chain'), {status: 'unknown', diag: 'missing_pattern,missing_checker,missing_waveform'})
    assert.deepEqual(await evaluate('multi-ip-impact'), {status: 'ok', diag: ''})
    assert.deepEqual(await evaluate('same-name-instance'), {status: 'ok', diag: ''})
    assert.deepEqual(await evaluate('combination-gap'), {status: 'unknown', diag: 'no_records'})
    assert.deepEqual(await evaluate('diagram-overlay'), {status: 'unknown', diag: 'no_records'})
    // profile/version boundaries
    assert.deepEqual(await evaluate('profile-change'), {status: 'unknown', diag: 'no_target_profile'})
    assert.deepEqual(await evaluate('profile-change', {target: 'unspecified'}), {status: 'unknown', diag: 'no_target_profile'})
    assert.deepEqual(await evaluate('profile-change', {target: 'P2'}), {status: 'rejected', diag: 'profile_differs_from_target'})
    assert.deepEqual(await evaluate('stale-evidence'), {status: 'unknown', diag: 'no_current_version'})
    assert.deepEqual(await evaluate('stale-evidence', {version: 'S2'}), {status: 'stale', diag: 'evidence_version_old'})
    // SoC scale is recorded on its own fixture, not the fixed 96 data
    const scale = await evaluate('scale-measurement')
    assert.equal(scale.status, 'ok')
    assert.equal(await view.locator('[data-soc-scenario]').getAttribute('data-soc-records'), '1')

    // clock-domain mixing is rejected by the evaluator loaded in the real page
    const mixed = await page.evaluate(async () => {
      const m = await import('/soc-evaluation-fixture.mjs')
      const r = (id, clockDomain, bridgeRef) => ({id, stage: 'rtl', clockDomain, bridgeRef})
      return [
        m.evaluateScenario({kind: 'requirement-chain', records: [r('a', 'clk_a'), r('b', 'clk_b')]}).diagnostics,
        m.evaluateScenario({kind: 'requirement-chain', records: [r('a', 'clk_a', 'cdc'), r('b', 'clk_b', 'cdc')]}).diagnostics.includes('clock_domain_mixed')]
    })
    assert.deepEqual(mixed, [['clock_domain_mixed'], false])

    const log = JSON.parse(await view.getAttribute('data-soc-log'))
    assert.equal(log.length, 11)
    assert.ok(log.every(e => !e.error))
    assert.deepEqual(errors, [])
    console.log('soc evaluation fixture browser ok')
  } finally {
    if (browser) await browser.close()
    if (server) server.kill()
  }
}
run().catch(e => { console.error(e); process.exit(1) })
