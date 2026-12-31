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
      server=spawn(process.env.AEL_PYTHON||'python',['-u','-c',"from serve import run; run(project='examples/sync_fifo',port=0)"],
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
    async function openMenus(target=button){
      for(let i=0;i<5;i++){
        const menu=page.locator('details:not([open])').filter({has:target}).first()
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
    const selectedId=await row.getAttribute('data-id')
    assert.equal(await row.getAttribute('aria-selected'),'true')
    await dialog.locator('[data-part="source-text"]').waitFor({state:'visible'})
    await page.waitForFunction(()=>!document.querySelector('#pattern-workbench [data-part="source-text"]')?.textContent.includes('読み込み中'))
    assert.doesNotMatch(await dialog.locator('[data-part="source-text"]').innerText(),/取得できません|版が変わりました|未判定/)
    await dialog.getByRole('button',{name:'戻る',exact:true}).click()
    await dialog.getByRole('button',{name:'進む',exact:true}).click()
    await page.waitForFunction(id=>document.querySelector('#pattern-workbench table[data-kind="checkpoint"] tr[aria-selected="true"]')?.dataset.id===id,selectedId)
    await dialog.getByRole('button',{name:'関連義務を表示'}).click()
    assert.match(await dialog.locator('section').filter({hasText:'関連義務'}).last().innerText(),/関連義務/)
    await dialog.getByRole('button',{name:'期待行を追加'}).click()
    await page.waitForFunction(id=>{
      const selected=document.querySelector('#pattern-workbench table[data-kind="checkpoint"] tr[aria-selected="true"]')
      return selected&&selected.dataset.id!==id
    },selectedId)
    const added=dialog.locator('table[data-kind="checkpoint"] tr[aria-selected="true"]')
    assert.notEqual(await added.getAttribute('data-id'),selectedId)
    await dialog.getByRole('button',{name:'レビュー',exact:true}).click()
    assert.match(await dialog.innerText(),/EXPECTED-TBD/)
    await dialog.getByRole('button',{name:'行を削除'}).click()
    await dialog.locator('table[data-kind="checkpoint"] tr[data-id]').first().getByRole('button',{name:'選択'}).click()
    const beforeDuplicate=await dialog.locator('table[data-kind="checkpoint"] tr[data-id]').count()
    await dialog.getByRole('button',{name:'行を複製'}).click()
    await page.waitForFunction(n=>document.querySelectorAll('#pattern-workbench table[data-kind="checkpoint"] tr[data-id]').length===n+1,beforeDuplicate)
    const count=await dialog.locator('table[data-kind="checkpoint"] tr[data-id]').count()
    await dialog.getByRole('button',{name:'レビュー',exact:true}).click()
    assert.match(await dialog.locator('[data-part="review-diff"]').innerText(),/added/)
    for(const [width,height] of [[1280,720],[1920,1080],[2560,1440]]){
      await page.setViewportSize({width,height})
      for(const light of [true,false])for(const zoom of [1.25,1.5]){
        await page.evaluate(({light,zoom})=>{
          document.body.classList.toggle('light',light)
          document.documentElement.style.zoom=String(zoom)
        },{light,zoom})
        assert.equal(await dialog.locator('[data-part="review"]').count(),1)
        assert.equal(await dialog.locator('[data-part="source-pane"]').count(),1)
        assert.equal(await dialog.locator('table[data-kind="checkpoint"] tr[data-id]').count(),count)
      }
    }
    await page.evaluate(()=>document.documentElement.style.zoom='')
    await dialog.getByRole('button',{name:'閉じる'}).click()
    await page.getByRole('dialog',{name:'未保存の検証パタン'}).getByRole('button',{name:'保持して続行'}).click()
    await openMenus()
    await button.click()
    assert.equal(await dialog.locator('table[data-kind="checkpoint"] tr[data-id]').count(),count)
    await dialog.getByRole('button',{name:'閉じる'}).click()
    await page.getByRole('dialog',{name:'未保存の検証パタン'}).getByRole('button',{name:'破棄して続行'}).click()
    const interactionButton=page.locator('#interaction-preview-open')
    await openMenus(interactionButton);await interactionButton.click()
    const interaction=page.locator('dialog[aria-label="動作組合せ候補"]')
    await interaction.locator('button[data-left="READ"][data-right="WRITE"]').click()
    await interaction.getByRole('button',{name:/OPC-FIFO-01/}).click()
    await interaction.locator('[data-expectation="E2"]').first().click()
    await interaction.getByRole('button',{name:'この期待から検証パタン Draft を作成'}).click()
    await dialog.waitFor({state:'visible'})
    assert.match(await dialog.locator('[data-part="case-origin"]').innerText(),/OPC-FIFO-01 \/ E2/)
    assert.match(await dialog.locator('[data-part="case-origin"]').innerText(),/ANC-SPEC-007/)
    await dialog.getByRole('button',{name:'組合せ case へ戻る'}).click()
    await page.getByRole('dialog',{name:'未保存の検証パタン'}).getByRole('button',{name:'保持して続行'}).click()
    await interaction.waitFor({state:'visible'})
    await interaction.getByRole('heading',{name:/OPC-FIFO-01/}).waitFor()
    console.log('pattern workbench browser acceptance: PASS')
  }finally{
    if(browser)await browser.close()
    if(server)server.kill()
  }
}
run().catch(e=>{console.error(e);process.exitCode=1})
