const assert=require('node:assert/strict')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')

async function run(){
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']})
  try{
    const page=await browser.newPage(),requests=[]
    await page.goto(process.env.AEL_WORKBENCH_URL)
    await page.exposeFunction('recordScoreboardRequest',url=>requests.push(url))
    await page.evaluate(async()=>{
      const {setupReferenceScoreboard}=await import('/features/verification-plan/reference-scoreboard.mjs')
      const button=document.createElement('button');button.textContent='Scoreboard test';document.body.append(button)
      const request=async url=>{
        await window.recordScoreboardRequest(url)
        return {ok:true,json:async()=>({snapshotId:'S',profileId:'P',data:{snapshotId:'S',profileId:'P',
          registration:{status:'unknown'},independence:{status:'unknown',reasons:[]},evidence:[]}})}
      }
      setupReferenceScoreboard(button,{request,snapshot:{snapshotId:'S',profileId:'P'}})
    })
    await page.getByRole('button',{name:'Scoreboard test'}).click()
    const dialog=page.getByRole('dialog',{name:'参照モデル独立性'})
    await dialog.getByText('登録済み根拠は未確認です。').waitFor()
    assert.match(requests[0],/reference-scoreboard\/registered\?/)
    await dialog.getByRole('button',{name:'入力候補を表示'}).click()
    await page.waitForFunction(()=>document.querySelector('dialog[aria-label="参照モデル独立性"] [data-status]').textContent==='')
    assert.match(requests[1],/reference-scoreboard\?/)
    console.log('registered scoreboard browser ok (mock request)')
  }finally{await browser.close()}
}
run().catch(e=>{console.error(e);process.exit(1)})
