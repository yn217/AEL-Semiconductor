/** AT-018: two real writes against an isolated copy must reject the stale one. */
const assert=require('node:assert/strict')
const {spawn}=require('node:child_process')
const {cp,mkdtemp,rm}=require('node:fs/promises')
const {tmpdir}=require('node:os')
const {resolve,join,dirname}=require('node:path')
const {createInterface}=require('node:readline')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')
const root=resolve(__dirname,'..')

async function run(){
  const temp=await mkdtemp(join(tmpdir(),'sael-review-'))
  let server,browser,lines
  try{
    const project=join(temp,'fixture')
    await cp(join(root,'examples/sync_fifo'),project,{recursive:true,
      filter:path=>!['.sael-cache','.sael-workbench'].includes(path.split(/[\\/]/).at(-1))})
    server=spawn(process.env.AEL_PYTHON||'python',['-u','-c',
      'import sys; from serve import run; run(sys.argv[1],0)',project],{cwd:root})
    lines=createInterface({input:server.stdout})
    const url=await new Promise((ok,fail)=>{
      const timeout=setTimeout(()=>fail(Error('Server startup timed out')),30000)
      server.once('error',fail);server.once('exit',code=>fail(Error('Server exited '+code)))
      lines.on('line',line=>{const m=line.match(/http:\/\/127\.0\.0\.1:\d+\//);if(m){clearTimeout(timeout);ok(m[0])}})
    })
    browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']})
    const page=await browser.newPage({viewport:{width:1280,height:720}})
    await page.goto(url)
    await page.locator('#jump option[value="REQ-FIFO-003"]').waitFor({state:'attached'})
    if(!await page.locator('#review-open').isVisible())await page.locator('#work-overflow summary').click()
    await page.locator('#review-open').click()
    await page.locator('#review-target option[value="TR-RTL-003-A"]').waitFor({state:'attached'})
    await page.locator('#review-target').selectOption('TR-RTL-003-A')
    await page.locator('#review-preview').getByText('wr_accept',{exact:false}).first().waitFor()
    await page.locator('#review-reason').fill('Isolated concurrent review test')
    await page.locator('#review-confirm').check()
    const statuses=[]
    await page.route('**/api/v1/reviews',async route=>{
      if(route.request().method()!=='POST')return route.continue()
      const first=await route.fetch();statuses.push(first.status())
      if(!first.ok())return route.fulfill({response:first})
      const second=await route.fetch();statuses.push(second.status())
      return route.fulfill({response:second})
    })
    await page.locator('#review-approve').click()
    await page.locator('#review-status').getByText('409',{exact:false}).waitFor()
    assert.deepEqual(statuses,[200,409])
    assert.equal(await page.locator('#review-approve').isDisabled(),true)
    assert.equal(await page.locator('#review-approve').evaluate(el=>document.activeElement===el),true)
    assert.equal(await page.locator('#review-status').evaluate(el=>!!el.closest('.review-head')),true)
    console.log('Concurrent review rejected with 409 and overwrite disabled: PASS')
  }finally{
    if(browser)await browser.close()
    lines?.close()
    if(server&&server.exitCode===null&&!server.killed)await new Promise(ok=>{server.once('exit',ok);server.kill()})
    if(dirname(resolve(temp))!==resolve(tmpdir()))throw Error('Unexpected temporary directory')
    await rm(temp,{recursive:true,force:true})
  }
}
run().catch(e=>{console.error(e);process.exitCode=1})
