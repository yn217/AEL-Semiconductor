// Focused real-API check for signal inventory search and trace navigation.
const assert=require('node:assert/strict')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')

async function run(){
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']})
  try{
    const page=await browser.newPage({viewport:{width:1920,height:1080}})
    const url=process.env.AEL_WORKBENCH_URL||'http://127.0.0.1:8765/'
    let ready=false
    for(let attempt=0;attempt<3&&!ready;attempt++){
      await page.goto(url)
      try{
        await page.waitForFunction(()=>[...document.querySelectorAll('button')].some(b=>b.textContent==='信号・データフロー追跡'),
          null,{timeout:10000})
        ready=true
      }catch{}
    }
    assert.ok(ready,'Workbench bootstrap did not complete')
    const overflow=page.locator('#work-overflow > summary')
    if(await overflow.isVisible())await overflow.click()
    await page.locator('details:has(button:text-is("信号・データフロー追跡")) > summary').click()
    await page.getByRole('button',{name:'信号・データフロー追跡',exact:true}).click()
    const dialog=page.getByRole('dialog',{name:'信号・データフロー追跡'})
    const select=dialog.getByLabel('対象信号')
    await select.locator('option').first().waitFor({state:'attached',timeout:60000})
    const endpoint=JSON.parse(await select.locator('option').first().getAttribute('value'))
    const search=dialog.getByLabel('信号を検索')
    const response=page.waitForResponse(r=>r.url().includes('/api/signal-dataflow/')&&r.url().includes('search=')&&r.ok())
    await search.fill(endpoint.signalRef)
    await response
    await select.locator('option').first().waitFor({state:'attached'})
    await dialog.getByRole('button',{name:'追跡',exact:true}).click()
    await dialog.locator('[data-signal-dataflow]').waitFor({state:'attached',timeout:30000})
    assert.notEqual(await dialog.locator('[data-signal-dataflow]').getAttribute('data-state'),'stale')
    assert.ok(await dialog.locator('[data-operation-log] li').count())
    console.log('signal inventory search and trace: PASS')
  }finally{await browser.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1})
