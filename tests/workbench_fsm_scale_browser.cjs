// Focused real Workbench integration with a large Core-normalized FSM fixture.
const assert=require('node:assert/strict')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')
const {spawn,execFileSync}=require('node:child_process')
const {mkdtempSync,rmSync,mkdirSync}=require('node:fs')
const {tmpdir}=require('node:os')
const {resolve}=require('node:path')
const {createInterface}=require('node:readline')

async function run(){
  const root=resolve(__dirname,'..'),temp=mkdtempSync(resolve(tmpdir(),'sael-fsm-scale-'))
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
    const page=await browser.newPage({viewport:{width:1280,height:720}}),errors=[]
    page.on('pageerror',e=>{errors.push(e.message);console.error('Page error:',e.message)})
    await page.route('**/api/fsm/*',async route=>{
      const real=await (await route.fetch()).json()
      const payload=JSON.parse(execFileSync(python,[resolve(__dirname,'fsm_editor_browser_fixture.py'),
        JSON.stringify([real.snapshotId,real.profileId,1500])],{cwd:root,encoding:'utf8',maxBuffer:16*1024*1024,
          env:{...process.env,PYTHONPATH:resolve(root,'src')}}))
      await route.fulfill({json:payload})
    })
    await page.goto(url);await page.locator('summary').filter({hasText:'ファイル'}).click()
    await page.getByRole('button',{name:'FSM',exact:true}).click()
    const view=page.locator('#fsm-view')
    try{await view.locator('[data-fsm-edge="T0000"]').waitFor({timeout:15000})}
    catch(error){console.error('FSM status:',await view.locator('[data-fsm-status]').innerText(),errors);throw error}
    assert.ok(await view.locator('svg [data-state]').count()<=250)
    assert.ok(await view.locator('svg [data-edge]').count()<=400)
    if(process.env.AEL_FSM_EVIDENCE){
      const out=resolve(process.env.AEL_FSM_EVIDENCE);mkdirSync(out,{recursive:true})
      const theme=()=>page.evaluate(()=>document.body.classList.contains('light')?'light':'dark')
      await page.screenshot({path:resolve(out,'fsm-'+await theme()+'.png')})
      await view.locator('[data-close]').click()
      await page.locator('.global-commands summary').filter({hasText:'表示'}).click();await page.locator('#theme').click()
      await page.locator('summary').filter({hasText:'ファイル'}).click();await page.getByRole('button',{name:'FSM',exact:true}).click()
      await view.locator('[data-fsm-edge="T0000"]').waitFor()
      await page.screenshot({path:resolve(out,'fsm-'+await theme()+'.png')})
    }
    const digest=await view.locator('[data-fsm-digest]').getAttribute('data-fsm-digest')
    await view.getByRole('button',{name:'拡大',exact:true}).click()
    assert.equal(await view.locator('[data-fsm-digest]').getAttribute('data-fsm-digest'),digest)
    await view.locator('[data-fsm-edge="T0000"]').click()
    await view.getByRole('button',{name:'draft編集'}).click()
    await view.locator('textarea[aria-label="guard"]').fill('changed')
    await view.getByRole('button',{name:'guardをdraftに反映'}).click()
    assert.notEqual(await view.locator('[data-fsm-digest]').getAttribute('data-fsm-digest'),digest)
    await view.getByRole('button',{name:'draftを戻す'}).click()
    assert.equal(await view.locator('[data-fsm-digest]').getAttribute('data-fsm-digest'),digest)
    await view.getByRole('button',{name:'状態×イベント'}).click()
    assert.ok(await view.locator('table tr').count()<=31)
    assert.ok(await view.locator('table td').count()<=403)
    const conflict=await page.evaluate(()=>{
      const key=Object.keys(localStorage).find(k=>k.startsWith('sael:fsm-layout:')&&k.endsWith(':FSM-LARGE'))
      const layout=JSON.parse(localStorage.getItem(key));layout.layoutRevision+=10;localStorage.setItem(key,JSON.stringify(layout));return layout.layoutRevision
    })
    assert.ok(conflict>0)
    await view.getByRole('button',{name:'縮小',exact:true}).click()
    assert.match(await view.locator('[data-fsm-status]').innerText(),/配置の版が変わりました/)
    assert.deepEqual(errors,[])
    console.log('PASS: large FSM bounded SVG/matrix, draft undo and layout revision conflict')
  }finally{if(browser)await browser.close();if(lines)lines.close();if(server)server.kill();rmSync(temp,{recursive:true,force:true,maxRetries:5,retryDelay:100})}
}
run().catch(e=>{console.error(e);process.exitCode=1})
