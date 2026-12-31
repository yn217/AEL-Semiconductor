const assert=require('node:assert/strict')
const {spawn}=require('node:child_process')
const path=require('node:path')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')
async function main(){
  const child=spawn(process.env.PYTHON||'python',['-B',path.join(__dirname,'workspace_layout_fixture_server.py')],{stdio:['pipe','pipe','inherit']})
  let browser
  try{
    const url=await new Promise((resolve,reject)=>{
      let output=''
      child.stdout.on('data',chunk=>{output+=chunk;const m=output.match(/WORKSPACE_FIXTURE (http:\/\/127\.0\.0\.1:\d+\/)/);if(m)resolve(m[1])})
      child.on('exit',code=>reject(Error('Fixture exited '+code)))
    })
    browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE,args:['--no-sandbox']})
    for(const colorScheme of ['light','dark']){
      const page=await browser.newPage({viewport:{width:980,height:760},colorScheme})
      await page.goto(url)
      await page.waitForFunction(()=>document.querySelector('#jump option[value="REQ-FIFO-002"]'))
      const scroll=page.locator('#desktop-compare-scroll')
      // Simulate a workspace narrowed by an adjacent dock.
      await page.locator('#workspace').evaluate(el=>{el.style.setProperty('width','650px','important');el.style.setProperty('max-width','650px','important')})
      await scroll.waitFor({state:'visible',timeout:3000})
      await scroll.click()
      assert.equal(await scroll.getAttribute('aria-pressed'),'true')
      const size=await page.locator('#workspace').evaluate(el=>({width:el.clientWidth,content:el.scrollWidth}))
      assert.ok(size.content>size.width,JSON.stringify(size))
      if(process.env.WORKSPACE_TRACE_DIR)await page.screenshot({path:path.join(process.env.WORKSPACE_TRACE_DIR,'desktop-compare-scroll-'+colorScheme+'.png')})
      await scroll.click()
      assert.equal(await scroll.getAttribute('aria-pressed'),'false')
      await page.close()
    }
    console.log('Desktop compare scroll: PASS')
  }finally{await browser?.close();child.stdin.end('\n')}
}
main().catch(error=>{console.error(error);process.exitCode=1})
