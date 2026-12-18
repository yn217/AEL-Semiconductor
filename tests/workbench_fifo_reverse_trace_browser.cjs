/** AT-002 / #130: run against a SAEL server for the stock examples/sync_fifo project. */
const assert = require('node:assert/strict')
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright')

// Checked against the fixture's trace records and its original Markdown.
// Keep these expectations independent of the Workbench relationship index.
const pointer = 'wr_ptr <= next_ptr(wr_ptr);'
const memory = 'mem[wr_ptr] <= wr_data;'
const pointerOwners = new Map([
  ['REQ-FIFO-001', '受理されたwriteデータは、resetによる廃棄がない限り、受理されたreadに対してFIFO順で応答する。'],
  ['REQ-FIFO-003-B', '未受理writeではwrite pointerを更新せず'],
  ['REQ-FIFO-006', '受理時に対応pointerを1増加し、DEPTH-1から0へwrapする。'],
])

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

    const ownerButtons = page.locator('#status button[data-id]')
    async function assertOwners(rtlText, ids, keyboard = false) {
      const row = page.locator('#rtl [data-hit]').filter({ hasText: rtlText })
      if (keyboard) await row.press('Enter')
      else await row.click()
      await page.waitForFunction(n =>
        document.querySelector('#status')?.textContent.startsWith('関連要求 '+n+' 件'), ids.length)
      assert.deepEqual((await ownerButtons.evaluateAll(items => items.map(item => item.dataset.id))).sort(),
        [...ids].sort(), rtlText)
    }

    // Adjacent memory write must not return the same requirements as pointer update.
    await assertOwners(memory, ['REQ-FIFO-001','REQ-FIFO-003-C'])
    for (const [id, text] of pointerOwners) {
      await assertOwners(pointer, [...pointerOwners.keys()], id === 'REQ-FIFO-006')
      await ownerButtons.and(page.locator('[data-id="'+id+'"]')).click()
      const hitHandle = await page.waitForFunction(({ id, text }) => {
        if (document.getElementById('jump')?.value !== id) return false
        const pane = document.getElementById('spec')
        const rows = [...pane.querySelectorAll('[data-linked="1"]')]
        if (rows.length !== 1) return false
        const [row] = rows
        const marked = [...row.querySelectorAll('mark')].map(m => m.textContent).join('')
        const a = pane.getBoundingClientRect(), b = row.getBoundingClientRect()
        return marked === text && b.bottom > a.top && b.top < a.bottom && row.dataset.sourceLine
      }, { id, text })
      console.log(id + ' → FIFO specification L' + await hitHandle.jsonValue())
      await hitHandle.dispose()
    }
    assert.deepEqual(errors, [])
    console.log('PASS: pointer reverse trace has all three owners and each exact visible specification range')
  } finally {
    await browser.close()
  }
}
run().catch(error => { console.error(error); process.exitCode = 1 })
