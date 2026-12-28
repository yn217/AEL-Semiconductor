/** AT-001 / #128: run against a SAEL server for the stock examples/sync_fifo project. */
const assert = require('node:assert/strict')
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright')

const requirement = 'REQ-FIFO-003'
const specText = 'pre[n]でfullの場合、wr_enが1でもwriteを受理しない。'
const targets = [
  ['ANC-RTL-WR-ACCEPT', 'assign wr_accept = rst_n && wr_en && !full;'],
  ['ANC-RTL-WR-GUARD', 'end else if (wr_accept) begin'],
  ['ANC-RTL-WR-PTR', 'wr_ptr <= next_ptr(wr_ptr);'],
  ['ANC-RTL-WR-MEM', 'mem[wr_ptr] <= wr_data;'],
]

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
    await page.locator('#jump option[value="'+requirement+'"]').waitFor({state:'attached'})
    await page.locator('#jump').selectOption(requirement)
    const specRow = page.locator('#spec [data-hit]').filter({ hasText: specText })
    await specRow.click()
    // The original sentence contains several anchors; select the parent in the
    // disambiguation UI, rather than applying a requirement ID via script.
    await page.locator('#status button[data-id="'+requirement+'"]').click()
    const related = page.locator('#links button[data-id]')
    assert.deepEqual((await related.evaluateAll(items => items.map(item => item.dataset.id))).sort(),
      targets.map(([id]) => id).sort())

    for (const [id, expected] of targets) {
      // B and C both trace to the write guard; don't drop either source.
      const expectedSources = id === 'ANC-RTL-WR-GUARD' ? 2 : 1
      await page.locator('#links button[data-id="'+id+'"]').click()
      const hit = await page.waitForFunction(({ expected, specText, expectedSources }) => {
        const rtl = document.getElementById('rtl').getBoundingClientRect()
        const rows = [...document.querySelectorAll('#rtl [data-linked="1"]')]
        if (rows.length !== 1) return false
        const [row] = rows
        const marked = [...row.querySelectorAll('mark')].map(m => m.textContent).join('')
        if (marked !== expected) return false
        const bounds = row.getBoundingClientRect()
        const dots = [...document.querySelectorAll('.link-overlay > circle')].filter(dot => dot.getClientRects().length)
        const points = dots.filter(dot => Number(dot.getAttribute('cx')) >= rtl.left)
        if (points.length !== 1 || dots.length - points.length !== expectedSources) return false
        const y = Number(points[0].getAttribute('cy'))
        if (y < Math.max(bounds.top, rtl.top) || y > Math.min(bounds.bottom, rtl.bottom)) return false
        if (![...document.querySelectorAll('#spec [data-linked="1"]')].some(row =>
          row.textContent.includes(specText))) return false
        return { line: Number(row.dataset.sourceLine), marked }
      }, { expected, specText, expectedSources }).catch(async error=>{
        const observed=await page.evaluate(()=>({
          jump:document.querySelector('#jump')?.value,
          candidate:document.querySelector('.candidate-state')?.textContent,
          rtl:[...document.querySelectorAll('#rtl [data-linked="1"]')].map(r=>({line:r.dataset.sourceLine,bounds:r.getBoundingClientRect().toJSON(),
            marks:[...r.querySelectorAll('mark')].map(m=>({text:m.textContent,bounds:m.getBoundingClientRect().toJSON()}))})),
          spec:[...document.querySelectorAll('#spec [data-linked="1"]')].map(r=>r.textContent),
          dots:[...document.querySelectorAll('.link-overlay > circle')].filter(d=>d.getClientRects().length)
            .map(d=>[d.getAttribute('cx'),d.getAttribute('cy')])
        }))
        throw Error(id+' '+JSON.stringify(observed),{cause:error})
      })
      const { line, marked } = await hit.jsonValue()
      assert.equal(await page.locator('#jump').inputValue(), requirement)
      assert.equal(await page.locator('.candidate-state').innerText(), '未承認候補 · L'+line)
      assert.equal(await page.locator('#candidate-preview').getAttribute('aria-pressed'), 'false')
      const codeHeight=await page.locator('#rtl').evaluate(el=>el.getBoundingClientRect().height)
      assert.ok(codeHeight>=100,'RTL source must remain readable at 1280×720: '+codeHeight)
      if(id===targets[0][0]&&process.env.AEL_SCREENSHOT_DIR){
        const {mkdir}=require('node:fs/promises'), {join}=require('node:path')
        await mkdir(process.env.AEL_SCREENSHOT_DIR,{recursive:true})
        await page.screenshot({path:join(process.env.AEL_SCREENSHOT_DIR,'dark.png')})
        await page.locator('summary').filter({hasText:'表示'}).first().click()
        await page.locator('#theme').click()
        await page.screenshot({path:join(process.env.AEL_SCREENSHOT_DIR,'light.png')})
      }
      console.log(id + ' L' + line + ': ' + marked)
    }
    assert.deepEqual(errors, [])
    console.log('PASS: REQ-FIFO-003 original source, four exact RTL ranges, only the chosen endpoint, no approval')
  } finally {
    await browser.close()
  }
}
run().catch(error => { console.error(error); process.exitCode = 1 })
