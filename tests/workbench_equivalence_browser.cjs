const assert=require('node:assert/strict')
const http=require('node:http')
const fs=require('node:fs')
const path=require('node:path')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')
const modulePath=path.join(__dirname,'..','viewer','features','verification-plan','pattern-comparison.mjs')
const html=`<!doctype html><meta charset="utf-8"><button id="open">Open</button><script type="module">
import {setupEquivalenceWorkbench} from '/module.mjs'
const record={title:'Pattern',preconditions:[],stimulus:[],expected:[],profiles:['P'],method:'simulation'}
setupEquivalenceWorkbench(document.querySelector('#open'),{
 snapshot:()=>({snapshotId:'S',profileId:'P'}),openAnchor:id=>window.anchor=id,
 request:async url=>{
  const q=new URL(url,location.href).searchParams
  const data=q.has('left')?{left:{id:q.get('left'),record,anchors:['A']},
    right:{id:q.get('right'),record,anchors:[]},comparison:{classification:'unknown',rationale:'signature missing'}}:
    {patterns:[{id:'L',title:'Left'},{id:'R',title:'Right'}],total:2,nextOffset:null}
  return {ok:true,json:async()=>({snapshotId:'S',profileId:'P',data})}
 }})
</script>`
async function run(){
  const server=http.createServer((req,res)=>{
    res.setHeader('content-type',req.url==='/module.mjs'?'text/javascript':'text/html')
    res.end(req.url==='/module.mjs'?fs.readFileSync(modulePath):html)
  })
  await new Promise(ok=>server.listen(0,'127.0.0.1',ok))
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']})
  try{
    const page=await browser.newPage()
    await page.goto('http://127.0.0.1:'+server.address().port)
    await page.locator('#open').click()
    const dialog=page.locator('dialog[open]')
    await dialog.locator('[data-right]').inputValue()
    await page.waitForFunction(()=>document.querySelector('[data-right]').value==='R')
    await dialog.locator('[data-compare]').click()
    await dialog.getByText('unknown · signature missing', {exact:false}).waitFor()
    assert.equal(await dialog.locator('section').count(),2)
    await dialog.getByRole('button',{name:'A',exact:true}).click()
    assert.equal(await page.evaluate(()=>window.anchor),'A')
    console.log('equivalence workbench browser: PASS')
  }finally{await browser.close();server.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1})
