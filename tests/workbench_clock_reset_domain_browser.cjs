const assert=require('node:assert/strict')
const fs=require('node:fs')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')
async function run(){
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']})
  try{
    const page=await browser.newPage()
    const source=fs.readFileSync('viewer/features/contracts/clock-reset-domain.mjs','utf8')
    await page.route('http://fixture.test/**',route=>{
      const js=route.request().url().endsWith('.mjs')
      return route.fulfill({contentType:js?'text/javascript':'text/html',body:js?source:'<main id="host"></main>'})
    })
    await page.goto('http://fixture.test/')
    await page.evaluate(async()=>{
      const m=await import('/clock.mjs')
      const host=document.querySelector('#host')
      const view={snapshotId:'S',profileId:'P',cells:[{source:'A',dest:'B',crossingIds:['C']}],
        crossings:[{id:'C',sourceClock:'A',destClock:'B',sourceDomain:'D1',destDomain:'D2',links:{source:'ANC'}}]}
      window.log=[]
      m.renderClockResetDomain(document,host,view,{current:'S',select:key=>log.push(key),
        jump:(kind,ref)=>log.push(kind+':'+ref)})
    })
    await page.locator('[data-select="A->B"]').click()
    assert.equal(await page.locator('[data-id="C"]').getAttribute('data-shared-cycle'),'false')
    await page.locator('[data-link="source"]').click()
    assert.deepEqual(await page.evaluate(()=>window.log),['A->B','source:ANC'])
    await page.evaluate(async()=>{
      const m=await import('/clock.mjs')
      m.renderClockResetDomain(document,document.querySelector('#host'),
        {snapshotId:'old',cells:[{source:'A',dest:'B'}],crossings:[],
         unassigned:[{id:'U',links:{source:'ANC'}}]}, {current:'S'})
    })
    assert.equal(await page.locator('[data-select]').isDisabled(),true)
    assert.equal(await page.locator('[data-link="source"]').isDisabled(),true)
    console.log('clock reset browser ok')
  }finally{await browser.close()}
}
run().catch(e=>{console.error(e);process.exit(1)})
