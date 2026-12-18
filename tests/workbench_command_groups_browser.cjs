/** Run against an already-started SAEL sync_fifo server; see the UX-R3 implementation notes. */
const assert = require('node:assert/strict')
const { mkdir } = require('node:fs/promises')
const { join } = require('node:path')
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright')

async function run() {
  const browser = await chromium.launch({
    executablePath: process.env.CHROMIUM_EXECUTABLE || undefined,
    args: process.env.CHROMIUM_EXECUTABLE ? ['--no-sandbox', '--disable-gpu'] : [],
  })
  const output = process.env.AEL_SCREENSHOTS
  try {
    const page = await browser.newPage({ viewport: { width: 1280, height: 720 }, locale: 'ja-JP' })
    const errors = []
    page.on('pageerror', error => errors.push(error.message))
    const capture = async name => {
      if (!output) return
      await mkdir(output, { recursive: true })
      await page.screenshot({ path: join(output, name), animations: 'disabled' })
    }
    const wait = async predicate => { await page.waitForFunction(predicate, undefined, {timeout: 8000}) }
    await page.goto(process.env.AEL_WORKBENCH_URL || 'http://127.0.0.1:8765/')
    await page.locator('#jump option[value="REQ-FIFO-001"]').waitFor({ state: 'attached', timeout: 45000 })
    await page.locator('#jump').selectOption('REQ-FIFO-001')
    assert.equal(await page.locator('body > header > button:not([hidden]):not(#fresh):not(#index-preview-open)').count(), 0)
    assert.equal(await page.locator('#work-commands [role=group]').count(), 4)
    assert.ok(await page.locator('#evidence-commands button').count() >= 5)
    await page.locator('#work-guide [data-next]').click()
    const candidate = page.locator('#links [data-id="ANC-RTL-RD-DATA"]')
    await wait(() => document.getElementById('candidate-preview')?.getAttribute('aria-pressed') === 'true')
    await wait(() => [...document.querySelectorAll('.link-overlay path[d]')].some(path => path.getAttribute('d').length > 0 && path.getBoundingClientRect().width > 0))
    await capture('after-dark.png')

    const display = page.locator('.global-commands summary').filter({ hasText: /^表示$/ })
    await display.focus()
    await page.keyboard.press('Enter')
    assert.ok(await page.locator('#theme').isVisible())
    await page.keyboard.press('Escape')
    assert.equal(await display.evaluate(el => el === document.activeElement), true)
    assert.equal(await page.locator('#theme').isVisible(), false)
    await display.click()
    await page.locator('#theme').click()
    await wait(() => document.body.classList.contains('light'))
    assert.equal(await page.locator('#jump').inputValue(), 'REQ-FIFO-001')
    await capture('after-light.png')
    await candidate.click()
    await wait(() => [...document.querySelectorAll('#rtl [data-source-line="50"]')].some(row => row.textContent.includes('rd_data <= mem[rd_ptr];')))
    // A drawn line is not enough: its sole visible RTL endpoint must be on the chosen row.
    await wait(() => {
      const rtl = document.getElementById('rtl').getBoundingClientRect()
      const row = document.querySelector('#rtl [data-source-line="50"]')?.getBoundingClientRect()
      if (!row) return false
      const points = [...document.querySelectorAll('.link-overlay > circle')]
        .filter(dot => dot.getClientRects().length && Number(dot.getAttribute('cx')) >= rtl.left)
      return points.length === 1 && points.every(dot => {
        const y = Number(dot.getAttribute('cy'))
        return y >= Math.max(row.top, rtl.top) && y <= Math.min(row.bottom, rtl.bottom)
      })
    })
    assert.match(await page.locator('.candidate-state').innerText(), /未承認候補 · L50/)

    await page.setViewportSize({ width: 1024, height: 576 })
    const overflow = page.locator('#work-overflow summary')
    await overflow.click()
    assert.equal(await page.locator('#work-overflow [role=group]').count(), 2)
    assert.ok(await page.locator('#link-lines').isVisible())
    await page.locator('#link-lines').click()
    await wait(() => document.getElementById('link-lines')?.getAttribute('aria-pressed') === 'false')
    await overflow.click()
    await page.locator('#link-lines').click()
    await wait(() => document.getElementById('link-lines')?.getAttribute('aria-pressed') === 'true')
    await page.setViewportSize({ width: 853, height: 480 })
    assert.ok(await page.locator('#work-guide [data-next]').isVisible())
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true)
    await page.setViewportSize({ width: 1920, height: 1080 })
    await page.locator('#split-orientation').click()
    await wait(() => document.getElementById('workspace')?.classList.contains('stacked'))
    await page.locator('#split-orientation').click()
    await wait(() => !document.getElementById('workspace')?.classList.contains('stacked'))

    assert.equal(await page.locator('#jump').inputValue(), 'REQ-FIFO-001')
    await page.locator('#right-kind').selectOption('pattern')
    const pattern = page.locator('#verification [data-id="VP-FIFO-001-01"]')
    const checkpoint = pattern.locator('[data-checkpoint="CP-01"]')
    await checkpoint.click()
    await wait(() => document.querySelector('#verification [data-id="VP-FIFO-001-01"] [data-checkpoint="CP-01"]')?.getAttribute('aria-pressed') === 'true')
    assert.match(await pattern.innerText(), /観測リンクなし/)
    assert.match(await page.locator('footer small').innerText(), /未実施/)
    await capture('after-checkpoint.png')
    const evidenceMenu = page.locator('.global-commands summary').filter({ hasText: /^検証資料$/ })
    await evidenceMenu.focus()
    await page.keyboard.press('Enter')
    await page.keyboard.press('Tab')
    assert.equal(await page.evaluate(() => document.activeElement.id), 'matrix-open')
    await page.keyboard.press('Enter')
    await page.locator('dialog#matrix[open]').waitFor()
    await page.keyboard.press('Escape')
    assert.equal(await page.locator('dialog#matrix').evaluate(dialog => dialog.open), false)
    await wait(() => document.activeElement === document.querySelector('#evidence-commands').previousElementSibling)
    const currentCp = page.locator('#verification [data-id="VP-FIFO-001-01"] [data-checkpoint="CP-01"]')
    assert.equal(await currentCp.getAttribute('aria-pressed'), 'true')
    assert.equal(await page.locator('#jump').inputValue(), 'REQ-FIFO-001')
    assert.deepEqual(errors, [])
    console.log('PASS: grouped commands, no duplicate header buttons, keyboard focus, responsive overflow, source/edge, split, and CP-01 not-run')
  } finally {
    await browser.close()
  }
}
run().catch(error => { console.error(error); process.exitCode = 1 })
