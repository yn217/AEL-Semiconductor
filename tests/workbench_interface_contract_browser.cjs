/** docs/39 §7.4: connection list -> both-end comparison entry, judged by DOM and selection log. */
const assert=require('node:assert/strict')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')
const {spawn}=require('node:child_process')
const {createInterface}=require('node:readline')
const {resolve}=require('node:path')

const ep=(instance,port,artifactId)=>({instance,port,artifactId,module:'m',order:0})
const payload={status:'available',module:'top',complete:true,total:2,items:[
  {id:'top:data',net:'data',slice:null,endpoints:[ep('u_a','out','A-a'),ep('u_b','inp','A-b')],
   context:{snapshot:'S1',profile:'P1'},
   sides:{rtl:'available',spec:'unknown',sva:'unknown'},direction:'unknown',compatibility:'unknown'},
  {id:'top:forged',net:'forged',slice:null,endpoints:[ep('u_a','x',null),ep('u_b','y',null)],
   sides:{rtl:'available',spec:'unknown',sva:'unknown'},direction:'probably-in',compatibility:'ok',
   context:{snapshot:'OLD',profile:'P1'}},
]}

async function run(){
  let browser,server
  try{
    let url=process.env.AEL_WORKBENCH_URL
    if(!url){
      server=spawn(process.env.AEL_PYTHON||'python',['-u','-c','from serve import run; run(port=0)'],{cwd:resolve(__dirname,'..')})
      const lines=createInterface({input:server.stdout})
      url=await new Promise((ok,fail)=>{
        const timer=setTimeout(()=>fail(Error('Server startup timed out')),30000)
        server.once('error',fail)
        lines.on('line',l=>{const m=l.match(/http:\/\/127\.0\.0\.1:\d+\//);if(m){clearTimeout(timer);ok(m[0])}})
      })
    }
    browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']})
    const page=await browser.newPage()
    await page.goto(url)
    await page.evaluate(async payload=>{
      const m=await import('/interface-contract.mjs')
      const host=document.createElement('div');host.id='ic';document.body.append(host)
      window.__sel=[]
      m.renderInterfaceContract(host,payload,{snapshot:'S1',profile:'P1'},s=>window.__sel.push(s))
      const bad=document.createElement('div');bad.id='ic2';document.body.append(bad)
      m.renderInterfaceContract(bad,{status:'missing',items:[]},{snapshot:'S1',profile:'P1'},()=>{})
    },payload)
    const row=page.locator('[data-connection="top:data"]')
    assert.equal(await row.locator('[data-field="direction"]').getAttribute('data-state'),'unknown')
    assert.match(await row.locator('[data-field="compatibility"]').innerText(),/未判定/)
    assert.equal(await row.locator('button[data-role="spec"]').isDisabled(),true)
    assert.equal(await row.locator('button[data-role="sva"]').isDisabled(),true)
    const forged=page.locator('[data-connection="top:forged"]')
    assert.equal(await forged.locator('[data-field="compatibility"]').getAttribute('data-state'),'stale')
    assert.equal(await forged.locator('[data-field="direction"]').getAttribute('data-state'),'stale')
    assert.equal(await forged.locator('button[data-role="rtl"]').isDisabled(),true)
    assert.equal(await page.locator('#ic2 [data-status="missing"]').count(),1)
    assert.equal(await page.locator('#ic2 [data-connection]').count(),0)
    await row.locator('button[data-role="rtl"]').click()
    const sel=await page.evaluate(()=>window.__sel)
    assert.deepEqual(sel.map(s=>[s.connectionId,s.role,s.snapshot,s.profile,s.endpoints.map(e=>e.instance+'.'+e.port).join()]),
      [['top:data','rtl','S1','P1','u_a.out,u_b.inp']])
    await row.locator('[data-endpoint="u_b.inp"]').click()
    const chosen=await page.evaluate(()=>window.__sel.at(-1).endpoint)
    assert.deepEqual(chosen,{instance:'u_b',port:'inp',artifactId:'A-b'})
    console.log('interface contract browser ok')
  }finally{
    if(browser)await browser.close()
    if(server)server.kill()
  }
}
run().catch(e=>{console.error(e);process.exit(1)})
