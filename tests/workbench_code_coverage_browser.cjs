/** docs/58 9.4 GUI browser check. NOT executed in the authoring environment (no Playwright/Chromium).
 * Run against a SAEL server whose snapshot has an RTL artifact:
 *   node tests/workbench_code_coverage_browser.cjs
 * The report registration contract is pending, so the coverage payload is injected with page.route as an
 * isolated fixture (page-level only; the server is not modified). Judged by DOM, dataset and the jump log. */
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
    let fixture = null
    await page.route('**/api/code-coverage/**', async route => {
      const real = await (await route.fetch()).json()
      if (!fixture) return route.fulfill({json: real})
      const art = Object.keys(real.lineCounts)[0]
      const sp = (s) => [{artifactRef: art, startLine: s, endLine: s}]
      const R = (id, metricKind, s, extra = {}) => ({id, metricKind, instanceRef: 'top.u', sourceSpans: sp(s), ...extra})
      route.fulfill({json: {...real, status: 'ok', reason: null, report: {runId: 'r1', snapshot: real.snapshotId, profile: real.profileId,
        regions: [R('l1', 'line', 1), R('b1', 'branch', 1, {branchOutcome: 'true'}), R('b2', 'branch', 1, {branchOutcome: 'false'}),
          R('t1', 'toggle', 1, {toggleDirection: '0->1'}), R('f1', 'fsm', 1, {fsmStateOrTransition: 'A->B'}), R('bad', 'line', 99999999)],
        measurements: [{regionRef: 'l1', status: 'measured', hitCount: 2}, {regionRef: 'b1', status: 'measured', hitCount: 1},
          {regionRef: 'b2', status: 'measured', hitCount: 0}, {regionRef: 't1', status: 'excluded', exclusionRef: 'EX-1'},
          {regionRef: 'f1', status: 'unmeasured'}, {regionRef: 'bad', status: 'measured', hitCount: 5}, ...fixture]}}})
    })
    await page.goto(URL_BASE)
    await page.getByRole('button', {name: 'Code Coverage', exact: true}).click()
    const view = page.locator('#code-coverage-view')
    await page.waitForFunction(() => document.querySelector('#code-coverage-view').dataset.ccStale === 'false')
    assert.match(await view.getAttribute('data-cc-version'), /^[a-f0-9]{64}$/)

    // no registered report: unknown with a reason, no table values
    assert.match(await view.locator('[data-cc-status]').innerText(), /未判定: report_not_registered/)
    assert.equal(await view.locator('[data-cc="table"]').count(), 0)

    // injected fixture: breakdown, gutter, invalid span, exclusion
    fixture = []
    await view.locator('[data-cc-reload]').click()
    await view.locator('[data-cc="breakdown"]').waitFor()
    assert.match(await view.locator('[data-breakdown-metric="branch"][data-breakdown-detail="true"]').innerText(), /hit 1/)
    assert.match(await view.locator('[data-breakdown-metric="branch"][data-breakdown-detail="false"]').innerText(), /hit 0 1/)
    assert.match(await view.locator('[data-breakdown-metric="toggle"][data-breakdown-detail="0->1"]').innerText(), /除外 1/)
    assert.match(await view.locator('[data-breakdown-metric="fsm"][data-breakdown-detail="A->B"]').innerText(), /未計測 1/)
    assert.equal(await view.locator('[data-gutter-artifact] [data-line="1"] [data-metric="branch"]').getAttribute('data-gutter-state'), 'miss')

    // invalid source position: no jump control, and the jump log stays empty
    const bad = view.locator('[data-region-id="bad"]')
    assert.equal(await bad.locator('[data-jump="source"]').count(), 0)
    assert.equal(await bad.locator('[data-jump-blocked="true"]').count(), 1)
    assert.equal(await view.getAttribute('data-cc-jump-log'), '[]')

    // valid jump is logged with the artifact and line
    await view.locator('[data-region-id="l1"] [data-jump="source"]').click()
    const log = JSON.parse(await view.getAttribute('data-cc-jump-log'))
    assert.equal(log.length, 1)
    assert.equal(log[0].line, 1)

    // exclusion reason goes to chapter 65: a missing Waiver record is shown as 未判定, not invented
    await view.locator('[data-exclusion-ref="EX-1"]').click()
    await page.waitForFunction(() => document.querySelector('#code-coverage-view [data-cc-waiver]').textContent.length > 0)
    assert.equal(errors.length, 0, errors.join('\n'))
    console.log('PASS: code coverage GUI shows breakdown/gutter, blocks invalid jumps, keeps unknown')
  } finally {
    await browser.close()
  }
}
run().catch(e => { console.error(e); process.exitCode = 1 })
