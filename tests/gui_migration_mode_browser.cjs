const assert=require('node:assert/strict')
const {execFileSync}=require('node:child_process')
let playwright
try{playwright=require(process.env.PLAYWRIGHT_MODULE||'playwright')}
catch{playwright=require(execFileSync('python',['-c','import pathlib,playwright; print(pathlib.Path(playwright.__file__).parent / "driver" / "package")'],{encoding:'utf8'}).trim())}

async function main(){
  const browser=await playwright.chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']})
  try{
    const page=await browser.newPage()
    await page.goto(process.env.AEL_WORKBENCH_URL||'http://127.0.0.1:8765/')
    await page.locator('#flow-specification:not([disabled])').waitFor()
    await page.locator('#project-context > summary').click()
    assert.match(await page.locator('[data-context-revision]').textContent(),/^[a-f0-9]{64}$/)
    assert.ok(await page.locator('[data-context-profile]').textContent())
    if(process.env.CONTEXT_SCREENSHOT_DIR){
      const fs=require('node:fs'),path=require('node:path'),dir=process.env.CONTEXT_SCREENSHOT_DIR
      fs.mkdirSync(dir,{recursive:true})
      for(const light of [false,true]){
        await page.evaluate(value=>{if(document.body.classList.contains('light')!==value)document.querySelector('#theme').click()},light)
        await page.screenshot({path:path.join(dir,'context-'+(light?'light':'dark')+'.png')})
      }
    }
    await page.locator('#project-context > summary').click()
    await page.locator('details:has(#project-open) > summary').click()
    await page.locator('#project-open').click()
    const settings=page.getByRole('dialog',{name:'プロジェクトと表示設定'})
    await settings.locator('[data-migration-mode]').selectOption('standard')
    await settings.locator('[data-mode-apply]').click()
    await settings.locator('[data-close]').click()
    assert.equal(await page.locator('#engineering-categories').isVisible(),false)
    assert.equal(await page.locator('#workflow-navigator-open').isVisible(),false)
    await page.reload()
    await page.locator('#flow-specification:not([disabled])').waitFor({state:'attached'})
    assert.equal(await page.locator('#engineering-categories').isVisible(),false)
    await page.locator('details:has(#project-open) > summary').click()
    await page.locator('#project-open').click()
    await settings.locator('[data-migration-mode]').selectOption('guided')
    await settings.locator('[data-mode-apply]').click()
    await settings.locator('[data-close]').click()
    assert.equal(await page.locator('#engineering-categories').isVisible(),true)
    assert.equal(await page.locator('#workflow-navigator-open').isVisible(),true)
    await page.locator('#flow-specification').click()
    await page.getByRole('dialog',{name:'作業ナビゲーション'}).waitFor()
    console.log('PASS: persisted standard comparison and guided rollback')
  }finally{await browser.close()}
}
main().catch(error=>{console.error(error);process.exitCode=1})
