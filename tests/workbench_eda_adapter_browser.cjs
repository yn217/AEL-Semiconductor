/** Isolated browser check of the actual EDA dialog and read-only adapter. */
const assert=require('node:assert/strict')
const http=require('node:http')
const fs=require('node:fs')
const path=require('node:path')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')
const root=path.join(__dirname,'..','viewer')
const requests=[]
const row={requirementId:'REQ-1',status:'pass',
  constraint:{id:'C1',metric:'slack',operator:'>=',value:1,unit:'ns',scope:'top',mode:'func',corner:'slow',domain:'clk'},
  measurement:{metric:'slack',value:1500,unit:'ps',method:'measured',scope:'top',mode:'func',corner:'slow',domain:'clk',
    artifactId:'REPORT-1',contentHash:'a'.repeat(64),sourceLine:4},
  provenance:{tool:{name:'STA',version:'2.0'}},runId:'RUN-1',runState:'current',value:'1.5',unit:'ns',margin:'0.5'}
const view={requestedMetrics:['slack','crossings'],acquiredMetrics:['slack'],missingMetrics:['crossings'],
  runs:[{runId:'RUN-1',tool:{name:'STA',version:'2.0'},state:'current',scopes:['top'],acquiredMetrics:['slack']}]}
const pageHtml=`<!doctype html><meta charset="utf-8"><link rel="stylesheet" href="/styles/style.css"><button id="open">open</button>
<script type="module">
import {setupEda} from '/features/waveform/eda.js'
setupEda({snapshotId:'a'.repeat(64),profileId:'P',session:'test'},()=> 'REQ-1',[],document.querySelector('#open'))
</script>`
const server=http.createServer((req,res)=>{
  requests.push({method:req.method,url:req.url,session:req.headers['x-sael-session']})
  if(req.url==='/'){res.setHeader('content-type','text/html');return res.end(pageHtml)}
  const pathname=new URL(req.url,'http://localhost').pathname
  if(['/features/waveform/eda.js','/features/waveform/eda-adapter.mjs','/features/waveform/sta-review.js','/features/waveform/eda-import.js','/styles/style.css'].includes(pathname)){
    res.setHeader('content-type',pathname.endsWith('.css')?'text/css':'text/javascript')
    return res.end(fs.readFileSync(path.join(root,pathname.slice(1))))
  }
  res.setHeader('content-type','application/json')
  if(pathname.startsWith('/api/v1/eda/'))return res.end(JSON.stringify({
    items:[row,{requirementId:'REQ-1',status:'missing',constraint:{id:'C2',metric:'crossings'}}],
    nextOffset:null,adapterView:view}))
  if(pathname.startsWith('/api/lines/'))return res.end(JSON.stringify(['slack 1500 ps']))
  res.statusCode=404;res.end('{}')
})
async function main(){
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve))
  let browser
  try{
    browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']})
    const page=await browser.newPage(), errors=[]
    page.on('pageerror',e=>errors.push(e.message))
    await page.goto('http://127.0.0.1:'+server.address().port+'/')
    await page.locator('#open').click()
    const dialog=page.locator('dialog[open]')
    await dialog.locator('[data-eda-overview]').waitFor()
    assert.match(await dialog.locator('[data-eda-overview]').innerText(),/未取得 crossings/)
    await dialog.locator('[data-eda-overview] summary').click()
    assert.match(await dialog.locator('[data-eda-run="RUN-1"]').innerText(),/STA · 2.0/)
    const cards=dialog.locator('[data-eda-requirement="REQ-1"]')
    assert.equal(await cards.count(),2)
    assert.match(await cards.nth(0).innerText(),/原値 1500 ps/)
    assert.match(await cards.nth(0).innerText(),/正規化値 1.5 ns/)
    assert.match(await cards.nth(1).innerText(),/測定 metric 未取得/)
    await cards.nth(0).getByRole('button',{name:'報告原文 L4'}).click()
    await cards.nth(0).locator('pre').getByText('slack 1500 ps').waitFor()
    if(process.env.EDA_SCREENSHOT_DIR){
      fs.mkdirSync(process.env.EDA_SCREENSHOT_DIR,{recursive:true})
      for(const theme of ['dark','light']){
        await page.evaluate(light=>document.body.classList.toggle('light',light),theme==='light')
        await dialog.screenshot({path:path.join(process.env.EDA_SCREENSHOT_DIR,theme+'.png')})
      }
    }
    assert.ok(requests.filter(r=>r.url.startsWith('/api/')).every(r=>r.method==='GET'&&r.session==='test'))
    assert.deepEqual(errors,[])
    await dialog.getByRole('button',{name:'閉じる'}).click()
    assert.equal(await page.locator('dialog[open]').count(),0)
    console.log('EDA adapter read-only dialog: PASS')
  }finally{
    if(browser)await browser.close()
    await new Promise(resolve=>server.close(resolve))
  }
}
main().catch(e=>{console.error(e);process.exitCode=1})
