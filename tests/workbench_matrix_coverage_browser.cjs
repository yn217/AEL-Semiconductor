/** AT-026 / #141: run against a SAEL server for the stock examples/sync_fifo project. */
const assert = require('node:assert/strict')
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright')

async function run() {
  const browser = await chromium.launch({
    executablePath: process.env.CHROMIUM_EXECUTABLE || undefined,
    args: process.env.CHROMIUM_EXECUTABLE ? ['--no-sandbox', '--disable-gpu'] : [],
  })
  try {
    const page = await browser.newPage({ viewport: { width: 1280, height: 720 }, locale: 'ja-JP' })
    page.setDefaultTimeout(10000)
    const errors = []
    page.on('pageerror', error => errors.push(error.message))
    await page.goto(process.env.AEL_WORKBENCH_URL || 'http://127.0.0.1:8765/')
    await page.locator('#jump option[value="REQ-FIFO-003"]').waitFor({state:'attached'})
    await page.locator('.global-commands summary').filter({hasText:/^検証資料$/}).click()
    await page.locator('#matrix-open').click()
    const matrix = page.locator('#matrix')
    const coverage = matrix.locator('.mx-coverage')
    await coverage.getByText('プロファイル全体の承認・証跡の充足率', {exact:true}).waitFor()
    assert.ok(await matrix.getByText('検索・絞り込みは表の行にのみ適用します。', {exact:true}).isVisible())
    assert.ok(await coverage.getByRole('button', {name:'実測 Coverage · 未測定'}).isDisabled())
    const fullCoverage = await coverage.innerText()
    assert.match(fullCoverage, /現行合格 0\/\d+/)
    assert.doesNotMatch(fullCoverage, /現行合格.*100%/)
    await matrix.locator('tbody tr').first().waitFor()
    await matrix.getByLabel('要求・義務・パターン・期待値を検索').fill('NO_SUCH_REQUIREMENT_FOR_TEST')
    await matrix.getByText('該当なし', {exact:true}).waitFor()
    assert.equal(await matrix.locator('tbody tr').count(), 0)
    assert.equal(await coverage.innerText(), fullCoverage)
    await matrix.getByLabel('要求・義務・パターン・期待値を検索').clear()
    await matrix.getByLabel('状態で絞り込み').selectOption('証跡不足')
    await matrix.locator('tbody tr').first().waitFor()
    assert.equal(await coverage.innerText(), fullCoverage)
    assert.deepEqual(errors, [])
    console.log('PASS: profile-wide completeness and measured coverage remain separate when matrix rows are filtered')
  } finally {
    await browser.close()
  }
}
run().catch(error => { console.error(error); process.exitCode = 1 })
