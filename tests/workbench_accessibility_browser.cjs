/** docs/78 6.2 Focus/ARIA. Run against a started sync_fifo server (AEL_WORKBENCH_URL). */
const assert = require('node:assert/strict')
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright')

async function run() {
  const browser = await chromium.launch({
    executablePath: process.env.CHROMIUM_EXECUTABLE || undefined,
    args: process.env.CHROMIUM_EXECUTABLE ? ['--no-sandbox', '--disable-gpu'] : [],
  })
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, locale: 'ja-JP' })
    const errors = []
    page.on('pageerror', error => errors.push(error.message))
    await page.goto(process.env.AEL_WORKBENCH_URL || 'http://127.0.0.1:8765/')
    await page.locator('#spec .raw').first.waitFor({ timeout: 45000 })

    for (const [bar, panel] of [['#spec-tabs', '#spec'], ['#artifact-tabs', '#rtl']]) {
      assert.equal(await page.locator(bar).getAttribute('role'), 'tablist')
      const tab = page.locator(`${bar} [role=tab][aria-selected=true]`)
      assert.equal(await tab.count(), 1)
      assert.equal(await page.locator(panel).getAttribute('role'), 'tabpanel')
      assert.equal(await page.locator(panel).getAttribute('aria-labelledby'), await tab.getAttribute('id'))
    }

    await page.locator('#navigator-toggle').click()
    await page.locator('#work-navigator .navigator-row').first.waitFor()
    const items = page.locator('#work-navigator [role=treeitem]')
    assert.ok(await items.count() > 0)
    assert.equal(await page.locator('#work-navigator [role=treeitem]:not([aria-selected])').count(), 0)

    const display = page.locator('.global-commands summary').filter({ hasText: /^表示$/ })
    await display.focus()
    await page.keyboard.press('Enter')
    await page.keyboard.press('Escape')
    assert.equal(await page.evaluate(() => document.activeElement.tagName), 'SUMMARY')
    assert.equal(await page.locator('#work-navigator').evaluate(e => e.matches('dialog')), false)

    await page.locator('#jump').selectOption('REQ-FIFO-001')
    await page.locator('#right-kind').selectOption('pattern')
    const grid = page.locator('#verification table[role=grid]')
    await grid.waitFor()
    assert.equal(await grid.locator('tbody tr[aria-selected=true]').count(), 1)
    const separator = page.locator('#verification [role=separator]')
    const before = Number(await separator.getAttribute('aria-valuenow'))
    await separator.focus()
    await page.keyboard.press('ArrowDown')
    assert.equal(Number(await separator.getAttribute('aria-valuenow')), before + 5)

    await page.locator('#follow').focus()
    await page.waitForTimeout(500)
    assert.equal(await page.evaluate(() => document.activeElement.id), 'follow')
    assert.deepEqual(errors, [])
    console.log('docs/78 6.2 accessibility ok')
  } finally {
    await browser.close()
  }
}

run().catch(error => { console.error(error); process.exit(1) })
