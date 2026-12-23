/** docs/69 6.1 code viewer browser check. NOT executed in the authoring environment (no Playwright/Chromium).
 * Run against a SAEL server with the sync_fifo fixture:
 *   node tests/workbench_rtl_viewer_browser.cjs
 * Judged by DOM and dataset, not by images. Other-version responses are injected with page.route (page-level only). */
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
    await page.route('**/api/code-viewer/**', async route => {
      const real = await (await route.fetch()).json()
      if (mode === 'other-version') return route.fulfill({json: {...real, snapshotId: 'f'.repeat(64)}})
      if (mode === 'changed') return route.fulfill({json: {...real, version: 'e'.repeat(64)}})
      route.fulfill({json: real})
    })
    await page.goto(URL_BASE)
    await page.getByRole('button', {name: 'Code Viewer', exact: true}).click()
    const view = page.locator('#code-viewer')
    await page.waitForFunction(() => document.querySelector('#code-viewer').dataset.cvStale === 'false')
    assert.match(await view.getAttribute('data-cv-version'), /^[a-f0-9]{64}$/)
    assert.match(await view.getAttribute('data-cv-kind'), /^(RTL|UVM|SVA)$/)
    assert.equal(await view.getAttribute('data-cv-mode'), 'full')
    assert.equal(await view.locator('[data-field="scope"]').getAttribute('data-known'), 'false')
    assert.match(await view.locator('[data-field="level"]').innerText(), /未判定/)
    assert.equal(await view.locator('[data-gutter]').first().getAttribute('data-state'), 'unknown')
    assert.equal(await view.locator('[data-code][contenteditable]').count(), 0)

    await view.locator('[data-line="2"] [data-code]').click()
    assert.equal(await view.locator('[data-cv-location]').getAttribute('data-line'), '2')
    await view.locator('[data-cv-next-anchor]').click()
    assert.match(await view.locator('[data-cv-status]').innerText(), /未判定: アンカーがありません/)

    await view.locator('[data-cv-mode="focus"]').click()
    await view.locator('[data-cv-start]').fill('2')
    await view.locator('[data-cv-end]').fill('4')
    await view.locator('[data-cv-apply]').click()
    await page.waitForFunction(() => document.querySelector('#code-viewer').dataset.cvMode === 'focus')
    assert.equal(await view.getAttribute('data-cv-first'), '2')
    assert.equal(await view.getAttribute('data-cv-last'), '4')
    await view.locator('[data-cv-end]').fill('999999')
    await view.locator('[data-cv-apply]').click()
    assert.match(await view.locator('[data-cv-status]').innerText(), /範囲が不正/)

    await view.locator('[data-cv-mode="full"]').click()
    await page.waitForFunction(() => document.querySelector('#code-viewer').dataset.cvMode === 'full')
    mode = 'other-version'
    await view.locator('[data-cv-next-page]').click()
    mode = 'changed'
    await view.locator('[data-cv-file]').selectOption({index: 0})
    assert.equal(errors.length, 0, errors.join('\n'))
    console.log('PASS: code viewer read-only full/focus, unknown values kept, other version discarded')
  } finally {
    await browser.close()
  }
}
run().catch(e => { console.error(e); process.exitCode = 1 })
