const assert=require('node:assert/strict')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')

async function run(){
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,
    args:process.env.CHROMIUM_EXECUTABLE?['--no-sandbox','--disable-gpu']:[]})
  try{
    const page=await browser.newPage({viewport:{width:1280,height:720},locale:'ja-JP'})
    await page.goto(process.env.AEL_WORKBENCH_URL||'http://127.0.0.1:8765/')
    await page.locator('#jump option[value="REQ-FIFO-003"]').waitFor({state:'attached'})
    await page.locator('#jump').selectOption('REQ-FIFO-003')
    await page.getByRole('button',{name:'比較根拠',exact:true}).click()
    const dialog=page.getByRole('dialog',{name:'比較対象と判断根拠'})
    await dialog.waitFor()
    assert.match(await dialog.locator('[data-title]').innerText(),/REQ-FIFO-003/)
    assert.match(await dialog.locator('[data-status-summary]').innerText(),/意味一致/)
    assert.match(await dialog.locator('[data-status-summary]').innerText(),/未確認/)
    await page.waitForFunction(()=>/full/i.test(document.querySelector('.comparison-focus [data-spec]')?.textContent||''),null,{timeout:10000})
      .catch(async error=>{throw Error(await dialog.innerText(),{cause:error})})
    assert.match(await dialog.locator('[data-pair-state]').innerText(),/関連付け/)
    const first=await dialog.locator('[data-rtl-label]').innerText()
    await dialog.locator('[data-next]').click()
    await page.waitForFunction(old=>document.querySelector('.comparison-focus [data-rtl-label]')?.textContent!==old,first)
    assert.match(await dialog.locator('[data-status-summary]').innerText(),/未確認/)
    if(process.env.AEL_SCREENSHOT_DIR){
      const {mkdir}=require('node:fs/promises'),{join}=require('node:path')
      await mkdir(process.env.AEL_SCREENSHOT_DIR,{recursive:true})
      await page.screenshot({path:join(process.env.AEL_SCREENSHOT_DIR,'comparison-dark.png')})
      await dialog.getByRole('button',{name:'閉じる'}).click()
      await page.locator('summary').filter({hasText:'表示'}).first().click()
      await page.locator('#theme').click()
      await page.getByRole('button',{name:'比較根拠',exact:true}).click()
      await page.screenshot({path:join(process.env.AEL_SCREENSHOT_DIR,'comparison-light.png')})
    }
    console.log('comparison focus browser: PASS')
  }finally{await browser.close()}
}
run().catch(error=>{console.error(error);process.exitCode=1})
