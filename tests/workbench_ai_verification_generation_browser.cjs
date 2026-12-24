/** AT-007 style: AI verification generation view keeps filter and selection when moving to the next unprocessed row. */
const assert=require('node:assert/strict')
const http=require('node:http')
const fs=require('node:fs')
const path=require('node:path')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')

const MODULE=path.join(__dirname,'..','viewer','features','verification-plan','ai-verification-generation.mjs')
const PAGE=`<!doctype html><meta charset="utf-8"><div id="gen"></div><script type="module">
import {buildRows,mountGenerationView} from '/m.mjs'
const tk=o=>({obligationId:o,profileId:'P',viewpointVersion:'v1'})
const ok=o=>({targetKey:tk(o),snapshotId:'S2',stimulus:'push',expected:'count+1',expectedOrigin:'approved_spec',observables:['count'],sourceAnchorRefs:['A1'],preconditions:['rst'],timing:'next clk',refutation:'inverted'})
const targets=['O1','O2','O3','O4','O5'].map(o=>({targetKey:tk(o),viewpoint:o==='O3'?'reset':'normal',specText:'spec '+o}))
const rows=buildRows(targets,[ok('O1'),ok('O2'),ok('O5')],{snapshotId:'S2',profileId:'P',viewpointVersion:'v1'})
window.__rows=rows
window.__ready=true
mountGenerationView(document.getElementById('gen'),rows,{selected:rows[0].key})
</script>`

async function run(){
  const server=http.createServer((q,s)=>{
    if(q.url==='/m.mjs'){s.setHeader('content-type','text/javascript');s.end(fs.readFileSync(MODULE))}
    else{s.setHeader('content-type','text/html');s.end(PAGE)}
  })
  await new Promise(r=>server.listen(0,'127.0.0.1',r))
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']})
  try{
    const page=await browser.newPage({viewport:{width:1280,height:720}})
    const errors=[]
    page.on('pageerror',e=>errors.push(e.message))
    await page.goto(`http://127.0.0.1:${server.address().port}/`)
    await page.waitForFunction(()=>window.__ready&&document.querySelector('#gen [data-zone="list"]'))
    const keys=await page.evaluate(()=>window.__rows.map(r=>r.key))
    const sel=()=>page.locator('#gen').getAttribute('data-selected')
    for(const z of ['list','spec','pattern','refutation'])assert.equal(await page.locator(`#gen [data-zone="${z}"]`).count(),1)
    assert.equal(await sel(),keys[0])
    await page.locator('#gen button[data-viewpoint="normal"]').click()
    assert.equal(await sel(),keys[0])
    assert.equal(await page.locator('#gen tr[data-key]').count(),4)
    await page.locator('#gen [data-action="next"]').click()
    assert.equal(await sel(),keys[3])
    assert.equal(await page.locator('#gen').getAttribute('data-filter'),'normal')
    assert.equal(await page.locator('#gen tr[aria-selected="true"]').getAttribute('data-key'),keys[3])
    assert.ok((await page.locator('#gen [data-zone="spec"]').innerText()).includes('spec O4'))
    await page.locator('#gen [data-action="next"]').click()
    assert.equal(await sel(),keys[3])
    assert.equal(await page.locator('#gen').getAttribute('data-boundary'),'true')
    assert.equal(await page.locator('#gen').getAttribute('data-filter'),'normal')
    const log=await page.evaluate(()=>document.getElementById('gen').__log.map(l=>l.op))
    assert.deepEqual(log,['filter','next','next'])
    assert.deepEqual(errors,[])
    console.log('AI verification generation next-unprocessed with filter/selection kept: PASS')
  }finally{await browser.close();server.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1})
