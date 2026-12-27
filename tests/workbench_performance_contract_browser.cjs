/** docs/48 9.4 performance contract in the real Workbench: button -> /api/v1/performance-contract -> budgets, distribution, timeline, stalls.
 * Run against a SAEL server (AEL_WORKBENCH_URL) or let this script start one:
 *   node tests/workbench_performance_contract_browser.cjs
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
    await page.locator('details').filter({has:page.getByText('性能契約',{exact:true})}).locator('summary').click()
    await page.getByRole('button', {name: '性能契約', exact: true}).click()
    const view = page.locator('#performance-contract-view')
    const logLength = async () => JSON.parse(await view.getAttribute('data-pf-log')).length
    const act = async (locator) => {
      const n = await logLength()
      await locator.click()
      await page.waitForFunction(c => {
        const dialog=document.querySelector('#performance-contract-view')
        return dialog && JSON.parse(dialog.dataset.pfLog).length > c
      }, n)
    }
    const status = () => view.locator('[data-pf-status]').getAttribute('data-pf-status')

    // profile mismatch: reported, nothing drawn
    await view.locator('[data-pf-target-profile]').fill('P-OTHER')
    await act(view.locator('[data-pf-load]'))
    assert.equal(await status(), 'profile_mismatch')
    assert.equal(await view.locator('[data-pf-budget]').count(), 0)

    // matching profile: budgets keep unknown apart from pass/fail
    await view.locator('[data-pf-target-profile]').fill('P-PERF-DEMO')
    await act(view.locator('[data-pf-load]'))
    assert.equal(await status(), 'ok')
    const states = await view.locator('[data-pf-budget]').evaluateAll(els => Object.fromEntries(els.map(e => [e.dataset.pfBudget, [e.dataset.pfBudgetState, e.dataset.pfReason]])))
    assert.deepEqual(states, {
      'B-BW': ['fail', ''], 'B-LAT': ['unknown', 'aggregation_mismatch'],
      'B-NOLIMIT': ['unknown', 'budget_undefined'], 'B-NOMEAS': ['unknown', 'measurement_missing']})
    assert.match(await view.locator('[data-pf-budget="B-LAT"]').textContent(), /unknown/)
    assert.doesNotMatch(await view.locator('[data-pf-budget="B-LAT"]').textContent(), /\b(pass|fail)\b/)

    // distribution and timeline
    assert.equal(await view.locator('[data-pf-distribution]').getAttribute('data-pf-distribution'), 'ok')
    const counts = await view.locator('[data-pf-bin]').evaluateAll(els => els.map(e => +e.dataset.pfCount))
    assert.equal(counts.reduce((a, b) => a + b, 0), 7)
    const txns = await view.locator('[data-pf-txn]').evaluateAll(els => els.map(e => [e.dataset.pfTxn, e.dataset.pfTxnState]))
    assert.deepEqual(txns, [['T1', 'complete'], ['T2', 'complete'], ['T3', 'incomplete']])
    assert.equal(await view.locator('[data-pf-interval="T1"]').count(), 1)
    assert.equal(await view.locator('[data-pf-interval="T3"]').count(), 0)
    assert.equal(await view.locator('[data-pf-txn-unknown="T4"]').count(), 1)

    // stall candidates: causality only with evidence
    assert.equal(await view.locator('[data-pf-stall="fifo"]').getAttribute('data-pf-causality'), 'evidenced')
    assert.equal(await view.locator('[data-pf-stall="arbiter"]').getAttribute('data-pf-causality'), 'unknown')
    assert.match(await view.locator('[data-pf-stall="arbiter"]').textContent(), /causality unknown/)

    // selection id
    await act(view.locator('[data-pf-stall="fifo"]'))
    assert.equal(await view.getAttribute('data-pf-selected'), 'stall:fifo')
    await act(view.locator('[data-pf-txn="T2"]'))
    assert.equal(await view.getAttribute('data-pf-selected'), 'transaction:T2')

    // other version: recorded measurements become unknown, never pass/fail
    await view.locator('[data-pf-target-snapshot]').fill('SNAP-OTHER')
    await act(view.locator('[data-pf-load]'))
    assert.equal(await view.locator('[data-pf-budget="B-BW"]').getAttribute('data-pf-budget-state'), 'unknown')
    assert.equal(await view.locator('[data-pf-budget="B-BW"]').getAttribute('data-pf-reason'), 'stale_snapshot_or_profile')

    const log = JSON.parse(await view.getAttribute('data-pf-log'))
    assert.ok(log.every(e => !e.error))
    await view.locator('[data-close]').click()
    // Exercise the explicit source-anchor callback with an isolated response.
    await page.evaluate(async()=>{
      const {setupPerformanceContract}=await import('/performance-contract.mjs')
      const button=document.createElement('button');button.id='pf-test-open';document.body.append(button)
      const data={status:'ok',budgets:[{budgetId:'B',status:'unknown',anchorRefs:['A1']}],
        distribution:{status:'unknown'},timeline:{items:[],unknown:[]},stallCandidates:[]}
      setupPerformanceContract(button,{snapshot:{snapshotId:'S'},profileId:'P',
        request:async()=>({ok:true,json:async()=>({snapshotId:'S',profileId:'P',data})}),
        jump:anchor=>{window.__pfJump=anchor}})
    })
    await page.locator('#pf-test-open').click()
    const nav=page.locator('#performance-contract-view').last()
    await nav.locator('[data-pf-load]').click()
    await nav.locator('[data-pf-budget="B"]').click()
    await nav.locator('[data-pf-anchor="A1"]').click()
    assert.equal(await page.evaluate(()=>window.__pfJump),'A1')
    assert.deepEqual(errors, [])
    console.log('performance contract browser ok')
  } finally {
    if (browser) await browser.close()
    if (server) server.kill()
  }
}
run().catch(e => { console.error(e); process.exit(1) })
