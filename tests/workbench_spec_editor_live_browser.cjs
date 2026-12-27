// Real Workbench acceptance for the bounded, snapshot-bound specification editor.
const assert=require('node:assert/strict')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')
const {spawn}=require('node:child_process')
const {createInterface}=require('node:readline')
const {resolve}=require('node:path')
const fs=require('node:fs')

async function run(){
  let server,browser
  try{
    let url=process.env.AEL_WORKBENCH_URL
    if(!url){
      server=spawn(process.env.AEL_PYTHON||'python',['-u','-c','from serve import run; run(port=0)'],{cwd:resolve(__dirname,'..')})
      url=await new Promise((ok,fail)=>{
        const timer=setTimeout(()=>fail(Error('Server startup timed out')),60000)
        server.once('error',fail)
        createInterface({input:server.stdout}).on('line',l=>{
          const m=l.match(/http:\/\/127\.0\.0\.1:\d+\//);if(m){clearTimeout(timer);ok(m[0])}
        })
      })
    }
    browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']})
    const page=await browser.newPage({viewport:{width:1920,height:1080}})
    await page.goto(url)
    const button=page.locator('button').filter({hasText:'仕様書作成エディタ'})
    await button.waitFor({state:'attached',timeout:60000})
    for(let i=0;i<5;i++){
      const menu=page.locator('details:not([open])').filter({has:button}).first()
      if(!await menu.count())break
      await menu.locator('summary').first().click()
    }
    await button.click()
    const picker=page.locator('dialog').filter({has:page.locator('[data-open]')})
    await picker.locator('[data-open]').click()
    const modal=page.locator('#spec-editor-dialog')
    await modal.waitFor({state:'visible'})
    const anchor=modal.locator('[data-element-id][data-editable="true"]').first()
    const id=await anchor.getAttribute('data-element-id')
    assert.ok(id,'resolved source anchor required')
    const operations=[]
    await anchor.click()
    operations.push({action:'select',anchor:id})
    await modal.locator('[data-action="add"]').click()
    await modal.getByLabel('選択した原文の置換候補').fill('仕様編集の受入候補')
    await modal.getByRole('tab',{name:'Markdown'}).click()
    assert.equal(await modal.getByLabel('選択した原文の置換候補').inputValue(),'仕様編集の受入候補')
    await modal.getByRole('button',{name:'閉じる'}).click()
    await modal.getByRole('alert').filter({hasText:'閉じてください'}).waitFor()
    await modal.getByRole('button',{name:'編集に戻る'}).click()
    assert.equal(await modal.getByLabel('選択した原文の置換候補').inputValue(),'仕様編集の受入候補')
    await modal.getByRole('button',{name:'Draft に反映'}).click()
    operations.push({action:'add',draft:await modal.locator('[data-draft]').innerText()})
    await modal.locator('[data-action="validate"]').click()
    operations.push({action:'validate'})
    const observations=[]
    for(const [width,height] of [[1280,720],[1920,1080],[2560,1440]]){
      await page.setViewportSize({width,height})
      for(const light of [true,false])for(const zoom of [1.25,1.5]){
        await page.evaluate(({light,zoom})=>{document.body.classList.toggle('light',light);document.documentElement.style.zoom=String(zoom)},{light,zoom})
        const state=await modal.locator('[data-spec-editor-shell]').count()
        assert.equal(state,1)
        observations.push({width,height,theme:light?'light':'dark',zoom,anchor:id,shellCount:state})
        if(process.env.SAEL_CAPTURE_EVIDENCE==='1'&&width===1920&&zoom===1.25){
          await page.screenshot({path:resolve(__dirname,'../evidence/browser/spec-editor-'+(light?'light':'dark')+'.jpg'),type:'jpeg',quality:80})
        }
      }
    }
    await page.evaluate(()=>document.documentElement.style.zoom='')
    await modal.locator('[data-action="undo"]').click()
    operations.push({action:'undo'})
    await modal.locator('[data-action="redo"]').click()
    operations.push({action:'redo'})
    await modal.getByRole('button',{name:'閉じる'}).click()
    await modal.getByRole('button',{name:'取消'}).click()
    operations.push({action:'close-cancel'})
    assert.equal(await modal.isVisible(),true)
    await modal.getByRole('button',{name:'閉じる'}).click()
    await modal.getByRole('button',{name:'このセッションで保持'}).click()
    operations.push({action:'retain'})
    assert.equal(await modal.count(),0)
    for(let i=0;i<5;i++){
      const menu=page.locator('details:not([open])').filter({has:button}).first()
      if(!await menu.count())break
      await menu.locator('summary').first().click()
    }
    await button.click()
    await picker.locator('[data-open]').click()
    await modal.getByRole('button',{name:'保持した Draft を再開'}).click()
    await modal.getByText('Draft を再検査して再開しました。').waitFor()
    assert.match(await modal.locator('[data-draft]').innerText(),/dirty/)
    assert.equal(await modal.locator('[data-action="undo"]').isEnabled(),true)
    operations.push({action:'resume'})
    await modal.getByRole('button',{name:'閉じる'}).click()
    await modal.getByRole('button',{name:'破棄'}).click()
    operations.push({action:'discard'})
    assert.equal(await modal.count(),0)
    if(process.env.SAEL_CAPTURE_EVIDENCE==='1')fs.writeFileSync(resolve(__dirname,'../evidence/browser/spec-editor-observations.json'),
      JSON.stringify({fixture:'examples/sync_fifo',operations,observations},null,2))
    console.log('spec editor live browser acceptance: PASS')
  }finally{if(browser)await browser.close();if(server)server.kill()}
}
run().catch(e=>{console.error(e);process.exitCode=1})

