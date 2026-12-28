// docs/66 §9.3. Isolated UI fixture, with deterministic evaluation response.
const assert=require('node:assert/strict')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')
const {spawn}=require('node:child_process')
const {createInterface}=require('node:readline')
const {resolve}=require('node:path')

async function run(){
  const server=process.env.AEL_WORKBENCH_URL?null:spawn(process.env.AEL_PYTHON||'python',['-u','-c','from serve import run; run(port=0)'],
    {cwd:resolve(__dirname,'..')})
  let browser
  try{
    const url=process.env.AEL_WORKBENCH_URL||await new Promise((ok,fail)=>{
      const timer=setTimeout(()=>fail(Error('Server startup timed out')),30000)
      server.once('error',fail)
      createInterface({input:server.stdout}).on('line',line=>{
        const m=line.match(/http:\/\/127\.0\.0\.1:\d+\//)
        if(m){clearTimeout(timer);ok(m[0])}
      })
    })
    browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']})
    const page=await browser.newPage()
    await page.goto(url)
    await page.evaluate(async()=>{
      const {setupVerificationSignoff}=await import('/verification-signoff.mjs')
      const button=document.createElement('button');button.id='signoff-probe';button.textContent='Signoff fixture'
      document.body.append(button)
      window.signoffLog=[]
      window.addEventListener('sael:anchor-jump',e=>window.signoffLog.push(e.detail.id))
      setupVerificationSignoff(button,{snapshot:{snapshotId:'S1',profileId:'P1'},request:async(path,opts)=>{
        window.signoffLog.push(path,JSON.parse(opts.body).snapshot)
        return {ok:true,json:async()=>({snapshotId:'S1',profileId:'P1',
          report:{overall:'pass',signedOff:false,scopeApprovalCurrent:false,missingStages:['checkpoint'],
            auditFindings:[{code:'EVIDENCE_AUDIT_NOT_CURRENT_PASS'}],baseline:{snapshotId:'S1',profileRefs:['P1']}},
          table:[{ip:'fifo',profile:'P1',gateRef:'G1',status:'incomplete',
            ratio:'1/2',unmet:['O2'],evidenceRefs:['E1'],ownerRef:'alice',riskRefs:['R1']}],
          details:{G1:[{obligationRef:'O1',checkpointRef:'C1',sourceAnchor:'A1',codeRef:'RTL1',evidenceRefs:['E1']},
            {obligationRef:'O2',checkpointRef:null,sourceAnchor:null,codeRef:null,evidenceRefs:[]}]}})}
      }})
    })
    await page.locator('#signoff-probe').click()
    const dlg=page.locator('#verification-signoff-view')
    await dlg.locator('[data-file]').setInputFiles({name:'fixture.json',mimeType:'application/json',buffer:Buffer.from('{}')})
    await dlg.locator('[data-evaluate]').click()
    const row=dlg.locator('[data-gate="G1"]')
    await row.waitFor()
    assert.match(await dlg.locator('p[data-status]').innerText(),/Sign-off 未成立/)
    assert.match(await dlg.locator('[data-summary]').innerText(),/checkpoint/)
    assert.equal(await row.getAttribute('data-status'),'incomplete')
    assert.match(await row.innerText(),/1\/2/)
    await row.click()
    await dlg.getByRole('button',{name:'義務 O1'}).click()
    await dlg.getByRole('button',{name:'checkpoint C1'}).click()
    await dlg.getByRole('button',{name:'証跡 E1'}).click()
    assert.equal(await dlg.locator('[data-detail] section').getByRole('button',{name:'義務 O1'}).count(),1)
    await dlg.getByRole('button',{name:'義務 O1'}).last().click()
    await dlg.getByRole('button',{name:'checkpoint C1'}).click()
    await dlg.getByRole('button',{name:'仕様原文 A1'}).click()
    assert.equal(await dlg.isVisible(),false)
    assert.deepEqual(await page.evaluate(()=>window.signoffLog),['/api/v1/signoff-preview','S1','A1'])
    console.log('verification signoff browser ok')
  }finally{if(browser)await browser.close();server?.kill()}
}
run().catch(e=>{console.error(e);process.exitCode=1})
