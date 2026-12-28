const assert=require('node:assert/strict')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')

async function run(){
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']})
  try{
    const page=await browser.newPage(),actions=[]
    let stale=false
    page.on('dialog',dialog=>dialog.accept())
    await page.route('**/api/v1/pattern-editor/draft',async route=>{
      const body=route.request().postDataJSON();actions.push(body.action)
      const saved={kind:'VerificationPattern',id:'VP-1',title:'old',revision:1,profiles:['P'],requirements:[],
        stimulus:[{id:'ST-01',event:'read',action:'read'}],expected:[]}
      await route.fulfill({json:{status:'draft',revision:stale?1:body.action==='save'?1:0,diagnostics:[],
        ...(stale&&body.action==='load'?{stale:true,pattern:saved,savedBaseRevision:1,savedSnapshotId:'OLD'}:{})}})
    })
    await page.goto(process.env.AEL_WORKBENCH_URL)
    await page.evaluate(async()=>{
      const {setupPatternWorkbench}=await import('/features/verification-plan/pattern-editor.mjs')
      const button=document.createElement('button');button.textContent='Pattern test';document.body.append(button)
      setupPatternWorkbench(button,{snapshotId:'S',profileId:'P',sessionId:'test',records:[{
        kind:'VerificationPattern',id:'VP-1',title:'FIFO',revision:1,profiles:['P'],requirements:[],preconditions:[],
        stimulus:[{id:'ST-01',event:'read',action:'read',repeat:1}],expected:[{id:'CP-01',stimulusRef:'ST-01',
          timing:'next',expected:'empty',observables:[],obligationRefs:[]}]}]})
    })
    await page.getByRole('button',{name:'Pattern test'}).click()
    const dialog=page.locator('#pattern-workbench')
    await dialog.getByText('保存済み Draft はありません。').waitFor()
    await dialog.getByRole('button',{name:'サーバーで検査'}).click()
    await dialog.getByText('Draft 検査が完了しました。').waitFor()
    await dialog.getByRole('button',{name:'Draft を保存'}).click()
    await dialog.getByText('Draft を保存しました。承認・実行は未確認です。').waitFor()
    stale=true
    await dialog.getByRole('button',{name:'保存版を再読込'}).click()
    await dialog.getByText('保存版と現行原本が異なります。自動マージは行いません。').waitFor()
    assert.equal(await dialog.getByRole('button',{name:'Draft を保存'}).isDisabled(),true)
    await dialog.getByRole('button',{name:'旧 Draft を手動再編集の候補に取り込む'}).click()
    await dialog.getByRole('button',{name:'手動確認後に再編集版を保存'}).click()
    await dialog.getByText('Draft を保存しました。承認・実行は未確認です。').waitFor()
    assert.deepEqual(actions,['load','preview','save','load','rebase'])
    console.log('pattern draft browser ok (mock API)')
  }finally{await browser.close()}
}
run().catch(e=>{console.error(e);process.exit(1)})
