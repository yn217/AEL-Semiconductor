/** GUI-70-01/04/05 real-browser evidence. Judges DOM, selected IDs and the operation log; screenshots are not used. */
const assert=require('node:assert/strict')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')
const {spawn}=require('node:child_process')
const {createInterface}=require('node:readline')
const {resolve}=require('node:path')
const {mkdtempSync,rmSync}=require('node:fs')
const {tmpdir}=require('node:os')
const {execFileSync}=require('node:child_process')

const SIZES=[[1280,720],[1920,1080],[2560,1440]]
const ZOOMS=[1,1.25,1.5]

async function run(){
  let browser,server,lines,fixture
  const evidence={ops:[],cases:[]}
  try{
    let url=process.env.AEL_WORKBENCH_URL
    if(!url){
      fixture=mkdtempSync(resolve(tmpdir(),'sael-multi-pane-'))
      const project=resolve(fixture,'project'), python=process.env.AEL_PYTHON||'python'
      execFileSync(python,[resolve(__dirname,'multi_file_fixture.py'),project],{cwd:resolve(__dirname,'..')})
      server=spawn(python,['-u','-c','import os; from serve import run; run(project=os.environ["AEL_FIXTURE"],port=0)'],
        {cwd:resolve(__dirname,'..'),env:{...process.env,AEL_FIXTURE:project}})
      lines=createInterface({input:server.stdout})
      url=await new Promise((ok,fail)=>{
        const timer=setTimeout(()=>fail(Error('Server startup timed out')),30000)
        server.once('error',fail);server.once('exit',code=>fail(Error('Server exited '+code)))
        lines.on('line',line=>{const m=line.match(/http:\/\/127\.0\.0\.1:\d+\//);if(m){clearTimeout(timer);ok(m[0])}})
      })
    }
    browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']})
    for(const [width,height] of SIZES)for(const zoom of ZOOMS)for(const scheme of ['light','dark']){
      // 125%/150% are emulated as device scale factor so CSS viewport shrinks like OS scaling.
      const ctx=await browser.newContext({viewport:{width:Math.round(width/zoom),height:Math.round(height/zoom)},deviceScaleFactor:zoom,colorScheme:scheme})
      const page=await ctx.newPage()
      const errors=[];page.on('pageerror',e=>errors.push(e.message))
      await page.goto(url)
      await page.locator('#jump option[value="REQ-FIFO-003"]').waitFor({state:'attached'})
      await page.locator('#jump').selectOption('REQ-FIFO-003')
      await page.waitForFunction(()=>document.querySelector('#status').textContent.startsWith('REQ-FIFO-003'))
      const operations=[{op:'select',id:'REQ-FIFO-003'}]
      await page.locator('#rtl').evaluate(el=>{el.scrollTop=40})
      const before=await page.evaluate(()=>({sel:document.querySelector('#jump').value,rtlTop:document.querySelector('#rtl').scrollTop,
        specTop:document.querySelector('#spec').scrollTop,left:document.querySelector('#spec').textContent.length,right:document.querySelector('#rtl').textContent.length}))
      const swapVisible=await page.locator('#swap').isVisible()
      if(swapVisible){
        await page.locator('#swap').click()
        operations.push({op:'swap'})
        await page.locator('#swap').click()
        operations.push({op:'swap'})
        const after=await page.evaluate(()=>({sel:document.querySelector('#jump').value,rtlTop:document.querySelector('#rtl').scrollTop,
          specTop:document.querySelector('#spec').scrollTop,left:document.querySelector('#spec').textContent.length,right:document.querySelector('#rtl').textContent.length}))
        assert.deepEqual(after,before,`swap x2 must restore position at ${width}x${height} z${zoom} ${scheme}`)
        const maximize=page.locator('[data-max-pane="right"]')
        if(await maximize.isVisible()){
          await maximize.click()
          operations.push({op:'maximize',pane:'right'})
          assert.equal(await page.locator('#spec').isVisible(),false)
          await maximize.click()
          operations.push({op:'restore'})
          const restored=await page.evaluate(()=>({selected:document.querySelector('#jump').value,
            rtlTop:document.querySelector('#rtl').scrollTop}))
          assert.equal(restored.selected,before.sel)
          assert.equal(restored.rtlTop,before.rtlTop)
        }
      }
      const layout=await page.evaluate(()=>({
        overflowX:document.documentElement.scrollWidth>window.innerWidth+1,
        specBox:document.querySelector('#spec').getBoundingClientRect().width,rtlBox:document.querySelector('#rtl').getBoundingClientRect().width,
        scheme:matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light'}))
      assert.equal(layout.scheme,scheme)
      assert.ok(layout.specBox>0&&layout.rtlBox>0,'both panes must be visible')
      assert.equal(layout.overflowX,false,'no page-level horizontal overflow')
      assert.deepEqual(errors,[])
      evidence.cases.push({width,height,zoom,scheme,swapVisible,selected:before.sel,layout,operations})
      evidence.ops.push(...operations)
      await ctx.close()
    }
    console.log(JSON.stringify(evidence))
  }finally{
    if(browser)await browser.close()
    lines?.close()
    if(server&&server.exitCode===null&&!server.killed)await new Promise(ok=>{server.once('exit',ok);server.kill()})
    if(fixture)rmSync(fixture,{recursive:true,force:true})
  }
}
run().catch(e=>{console.error(e);process.exitCode=1})
