// Focused browser acceptance for the registered pattern workbench.
const assert=require('node:assert/strict')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')
const {spawn}=require('node:child_process')
const {createInterface}=require('node:readline')
const {resolve}=require('node:path')

async function run(){
  let server,browser
  try{
    let url=process.env.AEL_WORKBENCH_URL
    if(!url){
      server=spawn(process.env.AEL_PYTHON||'python',['-u','-c','from serve import run; run(port=0)'],
        {cwd:resolve(__dirname,'..')})
      const lines=createInterface({input:server.stdout})
      url=await new Promise((ok,fail)=>{
        const timer=setTimeout(()=>fail(Error('Server startup timed out')),60000)
        server.once('error',fail)
        lines.on('line',l=>{const m=l.match(/http:\/\/127\.0\.0\.1:\d+\//);if(m){clearTimeout(timer);ok(m[0])}})
      })
    }
    browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']})
    const page=await browser.newPage({viewport:{width:1440,height:900}})
    await page.goto(url)
    const button=page.locator('button').filter({hasText:'検証パタン作成'})
    await button.waitFor({state:'attached',timeout:60000})
    async function openMenus(){
      for(let i=0;i<5;i++){
        const menu=page.locator('details:not([open])').filter({has:button}).first()
        if(!await menu.count())break
        await menu.locator('summary').first().click()
      }
    }
    await openMenus()
    await button.click()
    const dialog=page.locator('#pattern-workbench')
    await dialog.waitFor({state:'visible'})
    assert.ok(await dialog.locator('select option').count()>0,'registered patterns required')
    const row=dialog.locator('table[data-kind="checkpoint"] tr[data-id]').first()
    await row.getByRole('button',{name:'選択'}).click()
    await dialog.getByRole('button',{name:'行を複製'}).click()
    const count=await dialog.locator('table[data-kind="checkpoint"] tr[data-id]').count()
    await dialog.getByRole('button',{name:'レビュー',exact:true}).click()
    assert.match(await dialog.locator('[data-part="review-diff"]').innerText(),/added/)
    for(const width of [1280,1440,1920]){
      await page.setViewportSize({width,height:900})
      for(const light of [true,false])for(const zoom of [1.25,1.5]){
        await page.evaluate(({light,zoom})=>{
          document.body.classList.toggle('light',light)
          document.documentElement.style.zoom=String(zoom)
        },{light,zoom})
        assert.equal(await dialog.locator('[data-part="review"]').count(),1)
      }
    }
    await page.evaluate(()=>document.documentElement.style.zoom='')
    await dialog.getByRole('button',{name:'閉じる'}).click()
    await openMenus()
    await button.click()
    assert.equal(await dialog.locator('table[data-kind="checkpoint"] tr[data-id]').count(),count)
    console.log('pattern workbench browser acceptance: PASS')
  }finally{
    if(browser)await browser.close()
    if(server)server.kill()
  }
}
run().catch(e=>{console.error(e);process.exitCode=1})
