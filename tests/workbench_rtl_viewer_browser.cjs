// Real local project, bounded code windows, folding, search, history and stale replies.
const assert=require('node:assert/strict')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')
const {spawn,execFileSync}=require('node:child_process')
const {mkdtempSync,mkdirSync,rmSync}=require('node:fs')
const {tmpdir}=require('node:os')
const {resolve}=require('node:path')
const {createInterface}=require('node:readline')

async function run(){
  const root=resolve(__dirname,'..'),temp=mkdtempSync(resolve(tmpdir(),'sael-code-view-'))
  const project=resolve(temp,'project'),python=process.env.AEL_PYTHON||'python'
  let server,browser,lines
  try{
    execFileSync(python,[resolve(__dirname,'multi_file_fixture.py'),project],{cwd:root})
    server=spawn(python,['-u','-c','import os; from serve import run; run(project=os.environ["AEL_FIXTURE"],port=0)'],
      {cwd:root,env:{...process.env,AEL_FIXTURE:project}})
    lines=createInterface({input:server.stdout})
    const url=await new Promise((ok,fail)=>{
      const timer=setTimeout(()=>fail(Error('Server startup timed out')),30000)
      server.once('error',fail);server.once('exit',code=>fail(Error('Server exited '+code)))
      lines.on('line',line=>{const match=line.match(/http:\/\/127\.0\.0\.1:\d+\//);if(match){clearTimeout(timer);ok(match[0])}})
    })
    browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']})
    for(const scheme of ['light','dark']){
      const page=await browser.newPage({colorScheme:scheme,viewport:{width:1280,height:720}})
      const errors=[];page.on('pageerror',e=>errors.push(e.message))
      let wrongSnapshot=false
      await page.route('**/api/code-viewer/**',async route=>{
        if(!wrongSnapshot)return route.continue()
        const response=await route.fetch(),data=await response.json()
        return route.fulfill({json:{...data,snapshotId:'f'.repeat(64)}})
      })
      await page.goto(url);await page.locator('summary').filter({hasText:'ファイル'}).click()
      await page.getByRole('button',{name:'Code Viewer',exact:true}).click()
      const view=page.locator('#code-viewer')
      await view.locator('[data-cv-stale="false"]').count().catch(()=>0)
      await page.waitForFunction(()=>document.querySelector('#code-viewer')?.dataset.cvStale==='false')
      assert.equal(await view.locator('[data-code][contenteditable]').count(),0)
      await view.locator('[data-cv-file]').selectOption('ART-EXTRA')
      await page.waitForFunction(()=>document.querySelector('#code-viewer')?.dataset.cvStale==='false')
      await page.waitForFunction(()=>document.querySelector('#code-viewer')?.dataset.cvSyntax==='ready')
      assert.ok(await view.locator('.sv-keyword').count())
      await view.locator('[data-cv-fold]').click()
      const fold=view.locator('[data-fold-line="1"]')
      await fold.waitFor();await fold.click()
      assert.equal(await view.locator('[data-line="2"]').isVisible(),false)
      await view.locator('[data-cv-search] input').fill('r129')
      await view.locator('[data-cv-search] button').first().click()
      await view.locator('[data-cv-results] button').first().click()
      await page.waitForFunction(()=>document.querySelector('#code-viewer [data-cv-location]')?.dataset.line==='260')
      assert.equal(await view.locator('[data-cv-body] [data-line="260"]').isVisible(),true)
      if(process.env.AEL_CODE_EVIDENCE){const out=resolve(process.env.AEL_CODE_EVIDENCE);mkdirSync(out,{recursive:true});await page.screenshot({path:resolve(out,'code-viewer-'+scheme+'.png')})}
      await view.locator('[data-cv-back]').click()
      await page.waitForFunction(()=>document.querySelector('#code-viewer [data-cv-location]')?.dataset.line==='1')
      await view.locator('[data-cv-mode="focus"]').click()
      await view.locator('[data-cv-start]').fill('2');await view.locator('[data-cv-end]').fill('4')
      await view.locator('[data-cv-apply]').click()
      await page.waitForFunction(()=>document.querySelector('#code-viewer')?.dataset.cvMode==='focus')
      assert.equal(await view.getAttribute('data-cv-first'),'2');assert.equal(await view.getAttribute('data-cv-last'),'4')
      wrongSnapshot=true
      await view.locator('[data-cv-mode="full"]').click()
      await view.locator('[data-cv-retry]').waitFor()
      assert.match(await view.locator('[data-cv-status]').innerText(),/版が一致しない/)
      assert.equal(await view.locator('[data-cv-body] [data-line="2"]').count(),1)
      wrongSnapshot=false;await view.locator('[data-cv-retry]').click()
      await page.waitForFunction(()=>document.querySelector('#code-viewer')?.dataset.cvStale==='false')
      assert.deepEqual(errors,[])
      await page.close()
    }
    console.log('PASS: code viewer syntax, folds, search, history and focus in light/dark')
  }finally{if(browser)await browser.close();if(lines)lines.close();if(server)server.kill();rmSync(temp,{recursive:true,force:true,maxRetries:5,retryDelay:100})}
}
run().catch(e=>{console.error(e);process.exitCode=1})
