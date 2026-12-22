/** GUI-74-02..05: real-browser timeline acceptance. Fails until #transaction-timeline exists. */
const assert=require('node:assert/strict')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')

const VIEWPORTS=[[1280,720],[1920,1080],[2560,1440]]
const THEMES=['light','dark']
const ZOOMS=[1,1.25,1.5]

async function run(){
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']})
  try{
    for(const [w,h] of VIEWPORTS) for(const zoom of ZOOMS){
      const page=await browser.newPage({viewport:{width:w,height:h},deviceScaleFactor:zoom})
      await page.goto(process.env.AEL_WORKBENCH_URL||'http://127.0.0.1:8765/')
      const root=page.locator('#transaction-timeline')
      assert.equal(await root.count(),1,'#transaction-timeline is not implemented')
      for(const theme of THEMES){
        await page.evaluate(t=>document.documentElement.dataset.theme=t,theme)
        const lane=root.locator('[data-lane-origin]').first()
        await lane.waitFor()
        await root.locator('[data-event-id]').first().click()
        assert.ok(await page.evaluate(()=>document.querySelector('[data-event-id][aria-selected="true"]')!==null),'selection id not reflected in DOM')
      }
      await page.close()
    }
  }finally{await browser.close()}
}
run().catch(e=>{console.error(e.message);process.exit(1)})
