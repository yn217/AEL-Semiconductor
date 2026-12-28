/** Exercise the workflow categories against the local Workbench server. */
const assert=require('node:assert/strict')
const {execFileSync}=require('node:child_process')
const fs=require('node:fs')
const path=require('node:path')
let playwright
try{playwright=require(process.env.PLAYWRIGHT_MODULE||'playwright')}
catch{
  const driver=execFileSync('python',['-c','import pathlib,playwright; print(pathlib.Path(playwright.__file__).parent / "driver" / "package")'],{encoding:'utf8'}).trim()
  playwright=require(driver)
}
async function main(){
  const browser=await playwright.chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']})
  try{
    const page=await browser.newPage({viewport:{width:1440,height:900}}), errors=[]
    page.on('pageerror',error=>errors.push(error.message))
    await page.goto(process.env.AEL_WORKBENCH_URL||'http://127.0.0.1:8765/')
    await page.locator('#flow-specification').waitFor({state:'visible'})
    await page.waitForFunction(()=>!document.querySelector('#flow-specification').disabled)
    if(process.env.WORKFLOW_SCREENSHOT_DIR){
      const dir=process.env.WORKFLOW_SCREENSHOT_DIR
      fs.mkdirSync(dir,{recursive:true})
      for(const theme of ['dark','light']){
        await page.evaluate(light=>{
          if(document.body.classList.contains('light')!==light)document.querySelector('#theme').click()
        },theme==='light')
        await page.screenshot({path:path.join(dir,'workflow-'+theme+'.png')})
      }
    }
    const categories=[['specification','WF01'],['design','WF04'],['verification','WF05'],['review','WF08']]
    for(const [category,workflow] of categories){
      await page.locator('#flow-'+category).click()
      const dialog=page.getByRole('dialog',{name:'作業ナビゲーション'})
      await dialog.waitFor({state:'visible'})
      assert.equal(await dialog.locator('[data-workflow]').inputValue(),workflow)
      assert.ok(await dialog.locator('[data-scenario] option').count())
      await dialog.locator('[data-close]').click()
    }
    await page.locator('#flow-specification').click()
    const navigation=page.getByRole('dialog',{name:'作業ナビゲーション'})
    await navigation.locator('[data-workflow]').selectOption('WF03')
    await navigation.locator('[data-scenario]').selectOption('3')
    await navigation.locator('[data-activate]').click()
    await page.locator('#flow-specification').click()
    assert.equal(await navigation.locator('[data-workflow]').inputValue(),'WF03')
    assert.equal(await navigation.locator('[data-scenario]').inputValue(),'3')
    await navigation.locator('[data-close]').click()
    assert.deepEqual(errors,[])
    console.log('PASS: four workflow categories open their corresponding workspaces')
  }finally{await browser.close()}
}
main().catch(error=>{console.error(error);process.exitCode=1})
