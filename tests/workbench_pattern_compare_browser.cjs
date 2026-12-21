/** AT-004/005: compare a specification with real pattern checkpoints and code. */
const assert=require('node:assert/strict')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')

async function run(){
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']})
  try{
    const page=await browser.newPage({viewport:{width:1280,height:720},locale:'ja-JP'})
    const errors=[]
    page.on('pageerror',e=>errors.push(e.message))
    await page.goto(process.env.AEL_WORKBENCH_URL||'http://127.0.0.1:8765/')
    await page.locator('#jump option[value="REQ-FIFO-002"]').waitFor({state:'attached'})
    await page.locator('#jump').selectOption('REQ-FIFO-002')
    await page.locator('#compare-preset').selectOption('spec-pattern')
    const pattern=page.locator('#verification').getByText('Empty read拒否',{exact:true})
    await pattern.waitFor()
    assert.ok((await page.locator('#verification').innerText()).includes('rd_accept=0'))
    const scroll=await page.locator('#spec').evaluate(el=>el.scrollTop)
    await page.locator('#verification button[data-id="ANC-SVA-A-EMPTY-REJECT"]').click()
    await page.locator('#verification [data-linked="1"] mark').first().waitFor()
    assert.equal(await page.locator('#jump').inputValue(),'REQ-FIFO-002')
    assert.equal(await page.locator('#spec').evaluate(el=>el.scrollTop),scroll)
    assert.ok((await page.locator('#verification [data-linked="1"]').innerText()).includes('empty'))
    await page.locator('#pattern-back').click()
    await page.locator('#verification button[data-id="ANC-SB-ACCEPT"]').first().click()
    await page.locator('#rtl [data-linked="1"] mark').first().waitFor()
    assert.equal(await page.locator('#jump').inputValue(),'REQ-FIFO-002')
    assert.equal(await page.locator('#spec').evaluate(el=>el.scrollTop),scroll)
    assert.ok((await page.locator('#rtl [data-linked="1"]').innerText()).includes('rd_accept'))
    await page.locator('#compare-preset').selectOption('pattern-sva')
    if(!await page.locator('#follow').isVisible())await page.locator('#work-overflow summary').click()
    await page.locator('#follow').click()
    await page.locator('#spec button[data-checkpoint="CP-02"]').first().click()
    assert.equal(await page.locator('#follow').getAttribute('aria-pressed'),'false')
    assert.deepEqual(errors,[])
    console.log('Specification, pattern checkpoint and SVA source comparison: PASS')
  }finally{await browser.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1})
