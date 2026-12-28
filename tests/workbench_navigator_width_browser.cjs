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
      server=spawn(process.env.AEL_PYTHON||'python',['-u','-c','from serve import run; run(port=0)'],{cwd:resolve(__dirname,'..')})
      const lines=createInterface({input:server.stdout})
      url=await new Promise((ok,fail)=>{
        const timer=setTimeout(()=>fail(Error('Server startup timed out')),30000)
        server.once('error',fail)
        lines.on('line',line=>{const m=line.match(/http:\/\/127\.0\.0\.1:\d+\//);if(m){clearTimeout(timer);ok(m[0])}})
      })
    }
    browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']})
    const page=await browser.newPage({viewport:{width:1920,height:1080}})
    const errors=[]
    page.on('pageerror',e=>errors.push(e.message))
    await page.goto(url)
    if(await page.locator('#navigator-toggle').getAttribute('aria-expanded')!=='true')
      await page.locator('#navigator-toggle').click()
    await page.locator('.navigator-size summary').click()
    const slider=page.getByRole('slider',{name:'ナビの幅'})
    await slider.fill('320')
    await slider.dispatchEvent('change')
    await page.waitForFunction(()=>Object.keys(localStorage).some(k=>k.startsWith('sael:workspace:')&&localStorage.getItem(k)?.includes('"width":320')))
    await page.reload()
    await page.locator('#navigator-toggle[aria-expanded=true]').waitFor()
    assert.equal(await page.locator('#work-navigator').evaluate(e=>e.style.getPropertyValue('--navigator-width')),'320px')
    assert.deepEqual(errors,[])
    console.log('Navigator width persistence: PASS')
  }finally{if(browser)await browser.close();if(server)server.kill()}
}
run().catch(e=>{console.error(e);process.exitCode=1})
