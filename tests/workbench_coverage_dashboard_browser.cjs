/** #465: run against a SAEL server for the stock examples/sync_fifo project (not executed in the authoring environment). */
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
    await page.locator('#matrix .mx-coverage').getByRole('button', {name:'Coverage画面'}).click()
    const board = page.locator('#coverage-dashboard')
    await board.locator('.cov-bar').waitFor()
    const bar = await board.locator('.cov-bar').innerText()
    for (const word of ['scope:', 'IP:', 'profile:', 'snapshot:', '鮮度:']) assert.ok(bar.includes(word))
    assert.ok(await board.locator('.cov-aggregation').isVisible())
    const heads = await board.locator('thead th').allInnerTexts()
    for (const name of ['義務数', '計画充足', '実装リンク', '実行', 'PASS', '未決', '除外']) assert.ok(heads.includes(name))
    const unknown = board.locator('td[data-state="unknown"]').first()
    if (await unknown.count()) {
      assert.equal((await unknown.innerText()).split('\n')[0], '—')
      assert.ok((await unknown.locator('.cov-reason').innerText()).length > 0)
    }
    assert.doesNotMatch(await board.locator('td[data-state="unknown"]').allInnerTexts().then(a => a.join()), /%/)
    const row=board.locator('tbody tr').nth(1)
    const requirement=await row.locator('th').innerText()
    const detail=page.waitForResponse(r=>r.url().includes('/coverage-dashboard/members?')&&r.url().includes('requirement='))
    await row.locator('td[data-cell="plan"] button').click()
    const response=await detail
    assert.equal(response.status(),200)
    const scoped=await response.json()
    assert.ok(scoped.data.members.every(m=>m.requirementId===requirement))
    await board.getByRole('button',{name:'集計に戻る'}).click()
    await board.getByRole('tab', {name:'測定coverage'}).click()
    assert.equal(await board.getByRole('tab', {name:'測定coverage'}).getAttribute('aria-selected'), 'true')
    assert.deepEqual(errors, [])
    console.log('PASS: coverage dashboard shows filters, hierarchy table, unknown denominators and separate measured tab')
  } finally {
    await browser.close()
  }
}
run().catch(error => { console.error(error); process.exitCode = 1 })
