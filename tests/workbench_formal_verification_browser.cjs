/** docs/60 9.3 GUI browser check. NOT executed in the authoring environment (no Playwright/Chromium).
 * Run against a SAEL server:
 *   node tests/workbench_formal_verification_browser.cjs
 * The report registration contract is pending, so the payload is injected with page.route as an isolated
 * fixture (page-level only; the server is not modified). Judged by DOM and dataset, not by images. */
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
    let mode = 'real'
    await page.route('**/api/formal-verification/**', async route => {
      const real = await (await route.fetch()).json()
      if (mode === 'real') return route.fulfill({json: real})
      if (mode === 'other-version') return route.fulfill({json: {...real, snapshotId: 'f'.repeat(64)}})
      if (mode === 'other-profile') return route.fulfill({json: {...real, status: 'rejected', reason: 'profile_mismatch', report: null}})
      route.fulfill({json: {...real, status: 'ok', reason: null, report: {kind: 'formal', snapshotId: real.snapshotId,
        profileId: real.profileId, results: [{taskRef: 'T1', propertyRef: 'P1', normalizedStatus: 'falsified', acceptance: 'falsified',
          outOfScope: [{kind: 'blackbox', ref: 'u1'}],
          counterexample: {origin: 'formal', steps: [{step: 0, domain: 'clk', signals: [{symbol: 'a', value: 1}]},
            {step: 1, domain: null, signals: [{symbol: 'b', value: null}]}],
            initialState: null, assumptionRefs: ['A1'], violatedProperty: 'P1', unknown: ['initialState']}}],
        rejected: [{index: 1, taskRef: 'T9', reason: 'snapshot_or_profile_mismatch'}]}}})
    })
    await page.goto(URL_BASE)
    await page.getByRole('button', {name: 'Formal Verification', exact: true}).click()
    const view = page.locator('#formal-verification-view')
    await page.waitForFunction(() => document.querySelector('#formal-verification-view').dataset.fvStale === 'false')
    assert.match(await view.getAttribute('data-fv-version'), /^[a-f0-9]{64}$/)
    assert.match(await view.locator('[data-fv-status]').innerText(), /未判定: report_not_registered/)
    assert.equal(await view.locator('[data-fv-result]').count(), 0)

    mode = 'other-profile'
    await view.locator('[data-fv-reload]').click()
    await page.waitForFunction(() => /profile_mismatch/.test(document.querySelector('[data-fv-status]').textContent))
    assert.equal(await view.locator('[data-fv-result]').count(), 0)

    mode = 'other-version'
    await view.locator('[data-fv-reload]').click()
    await page.waitForFunction(() => /破棄/.test(document.querySelector('[data-fv-status]').textContent))
    assert.equal(await view.locator('[data-fv-result]').count(), 0)

    mode = 'fixture'
    await view.locator('[data-fv-reload]').click()
    await view.locator('[data-fv-result="T1"]').waitFor()
    assert.equal(await view.locator('[data-fv-lane="formal"]').getAttribute('data-available'), 'true')
    assert.equal(await view.locator('[data-fv-lane="simulation"]').getAttribute('data-available'), 'false')
    assert.match(await view.locator('[data-step="1"]').innerText(), /\[unknown\] b=unknown/)
    assert.match(await view.locator('[data-fv-initial]').innerText(), /initial: unknown/)
    assert.equal(await view.locator('[data-fv-out-of-scope] [data-kind="blackbox"]').count(), 1)
    assert.equal(await view.locator('[data-fv-rejected="snapshot_or_profile_mismatch"]').count(), 1)
    assert.equal(errors.length, 0, errors.join('\n'))
    console.log('PASS: formal verification GUI separates formal/simulation lanes, keeps unknown, drops other version/profile')
  } finally {
    await browser.close()
  }
}
run().catch(e => { console.error(e); process.exitCode = 1 })
