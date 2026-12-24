/** docs/77 6.1: measured bar heights, body minimum and drawer clamp in CSS px (DPR must not matter). */
const assert = require('node:assert/strict')
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright')

const BARS = {'body>header': 44, '#work-mode': 36, '#work-commands': 36, '#spec-tabs': 34,
  '#artifact-tabs': 34, '#trace-dock>header': 32, 'body>footer': 26}

async function check(browser, width, height, deviceScaleFactor){
  const context = await browser.newContext({viewport: {width, height}, deviceScaleFactor, locale: 'ja-JP'})
  const page = await context.newPage()
  const errors = []
  page.on('pageerror', e => errors.push(e.message))
  await page.goto(process.env.AEL_WORKBENCH_URL || 'http://127.0.0.1:8765/')
  await page.waitForFunction(() => document.querySelector('#jump option[value="REQ-FIFO-002"]'))
  const heights = await page.evaluate(bars => Object.fromEntries(Object.keys(bars).map(
    s => [s, document.querySelector(s).getBoundingClientRect().height])), BARS)
  for (const [selector, want] of Object.entries(BARS))
    assert.ok(Math.abs(heights[selector] - want) <= 0.5, `${selector} ${heights[selector]} != ${want} @${width}x${height}x${deviceScaleFactor}`)
  assert.ok((await page.locator('#work-area').boundingBox()).height >= 240)
  const nav = await page.locator('#navigator-toggle').getAttribute('aria-expanded')
  assert.equal(nav, width >= 1920 ? 'true' : 'false')
  await page.locator('[data-trace-toggle]').click()
  const drawer = (await page.locator('#trace-dock-body').boundingBox()).height
  assert.ok(drawer >= 120 && drawer <= 480, `drawer ${drawer}`)
  assert.ok((await page.locator('#work-area').boundingBox()).height >= 240)
  assert.deepEqual(errors, [])
  await context.close()
}

async function run(){
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM_EXECUTABLE || undefined, args: ['--no-sandbox']})
  try{
    for (const [w, h, dpr] of [[1280, 720, 1], [1920, 1080, 1], [1920, 1080, 2], [1440, 900, 1.5]])
      await check(browser, w, h, dpr)
    console.log('Workspace layout dimensions: PASS')
  }finally{await browser.close()}
}
run().catch(e => {console.error(e); process.exitCode = 1})
