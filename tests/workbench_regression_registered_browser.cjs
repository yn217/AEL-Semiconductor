const assert=require('node:assert/strict')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')

async function run(){
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']})
  try{
    const page=await browser.newPage()
    let stale=false
    await page.route('**/api/v1/regression-management?*',async route=>{
      const q=new URL(route.request().url()).searchParams,s=q.get('snapshot'),p=q.get('profile')
      await route.fulfill({json:{snapshotId:s,profileId:p,data:{snapshotId:stale?'old':s,profileId:p,status:'ok',batches:[{
        id:'B1',requiredTargets:[{testRef:'T1',profileId:p,seed:1}],attempts:[{attemptId:'A1',runId:'R1',testRef:'T1',profileId:p,
          seed:1,snapshotId:s,start:'2026-12-22T00:00:00Z',executionStatus:'completed',provenance:'tool',compileOk:true,
          exitCode:0,requiredCheckpointIds:['C1'],checkpoints:[{id:'C1',status:'pass'}]}]}]}}})
    })
    await page.goto(process.env.AEL_WORKBENCH_URL)
    await page.evaluate(async()=>{
      const {setupRegressionManagement}=await import('/features/verification-plan/regression-management.mjs')
      const button=document.createElement('button');button.textContent='回帰管理';document.body.append(button)
      setupRegressionManagement(button,{request:fetch,snapshot:{snapshotId:'S',profileId:'P'}})
    })
    await page.getByRole('button',{name:'回帰管理',exact:true}).click()
    const dialog=page.getByRole('dialog',{name:'Regression 管理'})
    await dialog.getByRole('button',{name:/T1.*最新: pass/}).click()
    assert.match(await dialog.innerText(),/A1/)
    stale=true
    await dialog.getByRole('button',{name:'登録済み実行を取得'}).click()
    await dialog.getByText('snapshot / profile が一致しません。').waitFor()
    assert.equal(await dialog.getByRole('button',{name:/T1.*最新/}).count(),0)
    console.log('registered regression browser ok (intercepted API)')
  }finally{await browser.close()}
}
run().catch(e=>{console.error(e);process.exit(1)})
