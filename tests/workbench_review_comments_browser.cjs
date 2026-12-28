// Exercise the real thread API and drawer against an isolated project copy.
const assert=require('node:assert/strict')
const {spawn}=require('node:child_process')
const {cp,mkdtemp,rm}=require('node:fs/promises')
const {tmpdir}=require('node:os')
const {resolve,join}=require('node:path')
const {createInterface}=require('node:readline')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')
const root=resolve(__dirname,'..')

async function run(){
  const temp=await mkdtemp(join(tmpdir(),'sael-review-browser-'))
  let server,browser,lines
  try{
    const project=join(temp,'fixture')
    await cp(join(root,'examples/sync_fifo'),project,{recursive:true,
      filter:p=>!['.sael-cache','.sael-workbench'].includes(p.split(/[\\/]/).at(-1))})
    server=spawn(process.env.AEL_PYTHON||'python',['-u','-c','import sys; from serve import run; run(sys.argv[1],0)',project],{cwd:root})
    lines=createInterface({input:server.stdout})
    const url=await new Promise((ok,fail)=>{
      const timer=setTimeout(()=>fail(Error('Server startup timed out')),60000)
      server.once('error',fail)
      lines.on('line',l=>{const m=l.match(/http:\/\/127\.0\.0\.1:\d+\//);if(m){clearTimeout(timer);ok(m[0])}})
    })
    browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']})
    const page=await browser.newPage({viewport:{width:1280,height:720}}), log=[]
    page.on('response',r=>{if(r.url().includes('/api/v1/review-threads'))log.push([r.request().method(),r.status()])})
    await page.goto(url)
    await page.locator('#jump').selectOption('REQ-FIFO-003-A')
    const toggle=page.locator('#review-thread-toggle')
    for(let i=0;i<5;i++){
      const menu=page.locator('details:not([open])').filter({has:toggle}).first()
      if(!await menu.count())break
      await menu.locator('summary').first().click()
    }
    const positions=()=>page.evaluate(()=>[...document.querySelectorAll('[data-pane], .pane')].map(e=>e.scrollTop))
    const before=await positions()
    await toggle.click()
    const drawer=page.locator('.review-thread-drawer[aria-label="レビューコメント"]')
    await drawer.getByPlaceholder('投稿者').fill('alice')
    await drawer.getByPlaceholder('コメントまたは解決理由').fill('**確認** <img src=x onerror=alert(1)>')
    await drawer.getByRole('button',{name:'スレッド作成'}).click()
    await drawer.locator('[data-thread-id]').waitFor()
    const thread=await drawer.locator('[data-thread-id]').getAttribute('data-thread-id')
    assert.match(thread,/^THREAD-/)
    assert.equal(await drawer.locator('.comment-body img,.comment-body script').count(),0)
    await drawer.getByPlaceholder('コメントまたは解決理由').fill('返信')
    await drawer.getByRole('button',{name:'返信',exact:true}).click()
    await page.waitForFunction(()=>document.querySelectorAll('.review-thread-drawer [data-comment-id]').length===2)
    await drawer.getByPlaceholder('コメントまたは解決理由').fill('確認済み')
    await drawer.getByRole('button',{name:'理由を記録して解決'}).click()
    await drawer.locator('[data-status="resolved"]').waitFor()
    await drawer.getByRole('button',{name:'再開',exact:true}).click()
    await drawer.locator('[data-status="reopened"]').waitFor()
    assert.match(await drawer.innerText(),/reopen/)
    for(const [width,height] of [[1280,720],[1920,1080],[2560,1440]]){
      await page.setViewportSize({width,height})
      for(const light of [true,false])for(const zoom of [1.25,1.5]){
        await page.evaluate(({light,zoom})=>{document.body.classList.toggle('light',light);document.documentElement.style.zoom=String(zoom)},{light,zoom})
        assert.equal(await drawer.locator('[data-thread-id]').getAttribute('data-thread-id'),thread)
      }
    }
    await page.evaluate(()=>document.documentElement.style.zoom='')
    await drawer.getByRole('button',{name:'閉じる'}).click()
    assert.equal(await toggle.getAttribute('aria-expanded'),'false')
    assert.deepEqual(await positions(),before)
    assert.ok(log.filter(([method,status])=>method==='POST'&&status===200).length>=4)
    console.log('review comments browser acceptance: PASS')
  }finally{
    if(browser)await browser.close()
    lines?.close()
    if(server&&server.exitCode===null&&!server.killed)await new Promise(ok=>{server.once('exit',ok);server.kill()})
    await rm(temp,{recursive:true,force:true})
  }
}
run().catch(e=>{console.error(e);process.exitCode=1})
