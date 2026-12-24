/** docs/65 9.3 GUI browser check. NOT executed in the authoring environment (no Playwright/Chromium).
 * Run against a SAEL server:
 *   node tests/workbench_verification_waiver_browser.cjs
 * The waiver payload is injected with page.route as an isolated page-level fixture; the server is not modified.
 * Judged by DOM and dataset, not by images. */
const assert = require('node:assert/strict')
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright')
const URL_BASE = process.env.AEL_WORKBENCH_URL || 'http://127.0.0.1:8765/'
const D = 'a'.repeat(64)

async function run() {
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM_EXECUTABLE || undefined,
    args: process.env.CHROMIUM_EXECUTABLE ? ['--no-sandbox', '--disable-gpu'] : []})
  try {
    const page = await browser.newPage({viewport: {width: 1280, height: 720}})
    page.setDefaultTimeout(10000)
    const errors = [], posted = []
    page.on('pageerror', e => errors.push(e.message))
    let mode = 'fixture'
    const waiver = (id, target, extra = {}) => ({id, kind: 'Waiver', lifecycle: 'approved', targetId: target, targetDigest: D,
      reason: 'unused', reviewer: 'alice', expiresAt: '2099-01-01T00:00:00Z',
      extensions: {risk: {category: 'not_applicable', impact: 'none', recheckConditions: 'on change', evidenceRefs: ['EV1']}}, ...extra})
    await page.route('**/api/verification-waivers/**', async route => {
      const real = await (await route.fetch()).json()
      if (mode === 'other-version') return route.fulfill({json: {...real, snapshotId: 'f'.repeat(64)}})
      if (mode === 'other-profile') return route.fulfill({json: {...real, profileId: 'other'}})
      route.fulfill({json: {...real, now: '2026-12-22T00:00:00Z',
        waivers: [waiver('W-OK', 'OB1', {profileId: real.profileId}), waiver('W-EXP', 'OB2', {profileId: real.profileId, expiresAt: '2026-12-01T00:00:00Z'}),
          waiver('W-STALE', 'OB3', {profileId: real.profileId, targetDigest: 'b'.repeat(64)})],
        shortfalls: [{id: 'OB1'}, {id: 'OB2'}, {id: 'OB3'}], digests: {OB1: D, OB2: D, OB3: D},
        reviews: {'W-OK': {reviewState: 'proposed', canApprove: true, targetDigest: D}}}})
    })
    await page.route('**/api/v1/reviews', async route => {
      posted.push(JSON.parse(route.request().postData()))
      route.fulfill({status: 200, json: {data: {recordId: 'REV-X'}}})
    })
    await page.goto(URL_BASE)
    await page.getByRole('button', {name: '検証除外', exact: true}).click()
    const view = page.locator('#verification-waiver-view')
    await page.waitForFunction(() => document.querySelector('#verification-waiver-view').dataset.wvStale === 'false')
    assert.match(await view.getAttribute('data-wv-version'), /^[a-f0-9]{64}$/)
    assert.match(await view.locator('[data-waiver-counts]').innerText(), /除外前 3 件 \/ 除外後 2 件/)
    assert.equal(await view.locator('[data-waiver="W-OK"]').getAttribute('data-status'), 'effective')
    assert.equal(await view.locator('[data-waiver="W-EXP"]').getAttribute('data-status'), 'expired')
    assert.equal(await view.locator('[data-waiver="W-STALE"]').getAttribute('data-status'), 'stale')
    assert.match(await view.locator('[role=alert]').innerText(), /OB2, OB3/)

    await view.locator('[data-wv-reason]').fill('ok')
    await view.locator('[data-waiver="W-OK"] [data-waiver-action="approve"]').click()
    await page.waitForFunction(() => document.querySelector('#verification-waiver-view').dataset.wvLastReview === 'approve:W-OK')
    assert.equal(posted.length, 1)
    assert.equal(posted[0].targetId, 'W-OK')
    assert.equal(posted[0].decision, 'approved')

    mode = 'other-profile'
    await view.locator('[data-wv-reload]').click()
    await page.waitForFunction(() => /破棄/.test(document.querySelector('[data-wv-status]').textContent))
    assert.equal(await view.locator('[data-waiver]').count(), 0)
    mode = 'other-version'
    await view.locator('[data-wv-reload]').click()
    await page.waitForFunction(() => /破棄/.test(document.querySelector('[data-wv-status]').textContent))
    assert.equal(await view.locator('[data-waiver]').count(), 0)
    assert.equal(errors.length, 0, errors.join('\n'))
    console.log('PASS: waiver GUI shows counts, restores expired/stale shortfalls, delegates to Review, drops other version/profile')
  } finally {
    await browser.close()
  }
}
run().catch(e => { console.error(e); process.exitCode = 1 })
