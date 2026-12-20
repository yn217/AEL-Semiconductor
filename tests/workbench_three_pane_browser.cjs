/** Targeted browser check for the wide comparison preset. */
const assert = require('node:assert/strict')
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright')

async function run(){
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,
    args:['--no-sandbox']})
  try{
    const page=await browser.newPage({viewport:{width:2560,height:1440},locale:'ja-JP'})
    const errors=[]
    page.on('pageerror',e=>errors.push(e.message))
    page.on('response',r=>{if(r.status()>=400&&!r.url().endsWith('/favicon.ico'))errors.push(r.status()+' '+r.url())})
    await page.goto(process.env.AEL_WORKBENCH_URL||'http://127.0.0.1:8765/')
    await page.waitForFunction(()=>document.querySelector('#jump option[value="REQ-FIFO-002"]')&&
      typeof document.querySelector('#three-pane').onclick==='function')
    await page.locator('#right-kind').selectOption('sva')
    await page.locator('#three-pane').click()
    assert.equal(await page.locator('#right-kind').inputValue(),'rtl')
    await page.locator('#compare-patterns').waitFor({state:'visible'})
    const bounds=await Promise.all(['#spec','#rtl','#compare-patterns'].map(s=>page.locator(s).boundingBox()))
    assert.ok(bounds.every(b=>b&&b.width>300))
    assert.ok(bounds[0].x+bounds[0].width<=bounds[1].x&&bounds[1].x+bounds[1].width<=bounds[2].x)
    if(process.env.AEL_SCREENSHOT_DIR){
      const {mkdir}=require('node:fs/promises')
      const {join}=require('node:path')
      await mkdir(process.env.AEL_SCREENSHOT_DIR,{recursive:true})
      await page.screenshot({path:join(process.env.AEL_SCREENSHOT_DIR,'dark.png')})
      await page.locator('summary').filter({hasText:'表示'}).first().click()
      await page.locator('#theme').click()
      await page.screenshot({path:join(process.env.AEL_SCREENSHOT_DIR,'light.png')})
    }
    await page.locator('#three-pane').click()
    assert.equal(await page.locator('#right-kind').inputValue(),'sva')
    assert.equal(await page.locator('#three-pane').getAttribute('aria-pressed'),'false')
    assert.deepEqual(errors,[])
    console.log('Wide preset and previous comparison restored: PASS')
  }finally{await browser.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1})
