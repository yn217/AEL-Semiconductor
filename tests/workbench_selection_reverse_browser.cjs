/** AT-007: run against an isolated sync_fifo fixture with a windowed Markdown source. */
const assert = require('node:assert/strict')
const { createHash } = require('node:crypto')
const { spawn } = require('node:child_process')
const { cp, mkdtemp, readFile, readdir, rm, writeFile } = require('node:fs/promises')
const { tmpdir } = require('node:os')
const { basename, join, resolve } = require('node:path')
const { createInterface } = require('node:readline')
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root=resolve(__dirname,'..')
const fixture=join(root,'examples','sync_fifo')
const a = 'REQ-FIFO-002', b = 'REQ-FIFO-005'
const markers={[a]:'pre[n]でemptyの場合', [b]:'rst_n=0のedgeでoccupancy'}
async function makeFixture(dir){
  const project=join(dir,'fifo')
  await cp(fixture,project,{recursive:true,filter:path=>!['.sael-cache','.sael-workbench','__pycache__'].includes(basename(path))})
  const source=join(project,'specs','fifo.md')
  const changed=Buffer.concat([await readFile(source),Buffer.from('\n'+'Windowing control outside requirements.\n'.repeat(550))])
  await writeFile(source,changed)
  const digest=createHash('sha256').update(changed).digest('hex')
  const artifact=join(project,'.sael','artifacts','ART-SPEC.json')
  const record=JSON.parse(await readFile(artifact,'utf8'))
  record.contentHash=digest
  await writeFile(artifact,JSON.stringify(record,null,2)+'\n')
  const anchors=join(project,'.sael','anchors')
  for(const name of (await readdir(anchors)).filter(n=>n.endsWith('.json'))){
    const path=join(anchors,name), anchor=JSON.parse(await readFile(path,'utf8'))
    if(anchor.artifact!=='ART-SPEC'||!anchor.snapshot?.contentHash)continue
    anchor.snapshot.contentHash=digest
    await writeFile(path,JSON.stringify(anchor,null,2)+'\n')
  }
  return project
}
async function serve(project, exercise){
  const server=spawn(process.env.AEL_PYTHON||'python',['-u','-c','import sys; from serve import run; run(sys.argv[1],0)',project],{cwd:root})
  const log=createInterface({input:server.stdout})
  let stderr=''
  server.stderr.on('data',chunk=>{stderr+=String(chunk)})
  try{
    const url=await new Promise((res,rej)=>{
      const timeout=setTimeout(()=>rej(Error('Server did not start: '+stderr)),30000)
      const fail=err=>{clearTimeout(timeout);rej(err)}
      server.once('error',fail)
      server.once('exit',code=>fail(Error('Server exited '+code+': '+stderr)))
      log.on('line',line=>{
        const m=line.match(/http:\/\/127\.0\.0\.1:\d+\//)
        if(m){clearTimeout(timeout);res(m[0])}
      })
    })
    await exercise(url)
  }finally{log.close();server.kill()}
}
const activeRows = () => [...document.querySelectorAll('#spec [data-source-line].selected, #spec .raw.selected')]
  .map(row => [row.dataset.sourceLine || '', row.textContent.trim()])
const ready = async (page,url) => {
  await page.goto(url)
  await page.locator('#jump option[value="'+b+'"]').waitFor({state:'attached',timeout:30000})
}
const rows = async page => page.evaluate(activeRows)

async function exercise(url){
  const browser = await chromium.launch({
    executablePath: process.env.CHROMIUM_EXECUTABLE || undefined,
    args: process.env.CHROMIUM_EXECUTABLE ? ['--no-sandbox','--disable-gpu'] : [],
  })
  const viewport={width:1280,height:720}
  try{
    const reference=await browser.newPage({viewport})
    const expected=new Map()
    await ready(reference,url)
    for(const id of [a,b]){
      await reference.locator('#jump').selectOption(id)
      await reference.waitForFunction(([id,marker])=>document.querySelector('#status').textContent.startsWith(id+'　')&&
        [...document.querySelectorAll('#spec .raw.selected')].some(row=>row.textContent.includes(marker)),[id,markers[id]])
      expected.set(id,await rows(reference))
    }
    assert.notDeepEqual(expected.get(a),expected.get(b))
    await reference.context().close()

    const page=await browser.newPage({viewport})
    const errors=[]
    page.on('pageerror',error=>errors.push(error.message))
    await page.addInitScript(()=>{
      // Retain genuine responses until released by the harness. Only the
      // transport ignores abort; SAEL still sees each original AbortSignal.
      const nativeFetch=window.fetch.bind(window)
      const entries=[]
      window.reverseSource={step:0,active:true,entries}
      window.fetch=(input,options)=>{
        const path=new URL(typeof input==='string'?input:input.url,location.href).pathname
        if(!window.reverseSource.active||!/^\/api\/lines\/ART-SPEC\//.test(path))
          return nativeFetch(input,options)
        const gate={step:window.reverseSource.step,signal:options?.signal,path,ready:false,released:false,status:null}
        entries.push(gate)
        return new Promise((resolve,reject)=>{
          nativeFetch(input,{...options,signal:undefined}).then(response=>{
            gate.status=response.status
            gate.release=()=>{gate.released=true;resolve(response)}
            gate.ready=true
          },error=>{
            gate.release=()=>{gate.released=true;reject(error)}
            gate.ready=true
          })
        })
      }
    })
    await ready(page,url)
    for(let step=1;step<=100;step++){
      const id=step%2?a:b
      await page.evaluate(step=>{ window.reverseSource.step=step },step)
      await page.locator('#jump').selectOption(id)
      await page.waitForFunction(step=>window.reverseSource.entries.some(x=>x.step===step),step,{timeout:5000})
    }
    await page.waitForFunction(()=>window.reverseSource.entries.every(x=>x.ready))
    const captured=await page.evaluate(()=>window.reverseSource.entries.map((x,i)=>({i,step:x.step,status:x.status,aborted:!!x.signal?.aborted})))
    assert.equal(new Set(captured.filter(x=>x.step>0).map(x=>x.step)).size,100)
    assert.ok(captured.every(x=>x.status===200))
    const latest=captured.filter(x=>x.step===100)
    const older=captured.filter(x=>x.step<100)
    assert.ok(older.length>=99)
    await page.evaluate(ids=>{
      window.reverseSource.active=false
      for(const i of ids)window.reverseSource.entries[i].release()
    },latest.map(x=>x.i).reverse())
    await page.waitForFunction(([id,marker])=>document.querySelector('#status').textContent.startsWith(id+'　')&&
      [...document.querySelectorAll('#spec .raw.selected')].some(row=>row.textContent.includes(marker)),[b,markers[b]])
    assert.deepEqual(await rows(page),expected.get(b))
    const releaseOrder=older.map(x=>x.i).reverse()
    for(const i of releaseOrder){
      await page.evaluate(async index=>{
        window.reverseSource.entries[index].release()
        await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))
      },i)
      assert.match(await page.locator('#status').innerText(),new RegExp('^'+b))
      assert.deepEqual(await rows(page),expected.get(b),'older response repainted the selected source')
    }
    assert.equal(await page.locator('#jump').inputValue(),b)
    assert.deepEqual(errors,[])
    console.log(JSON.stringify({case:'AT-007',selections:100,releasedInReverse:older.length,
      newestRequests:latest.length,abortedOlderTransport:older.filter(x=>x.aborted).length,
      finalRequirement:b,selectedRows:expected.get(b).map(x=>x[0]),browser:browser.version(),passed:true}))
  }finally{await browser.close()}
}
async function main(){
  const dir=await mkdtemp(join(tmpdir(),'ael-reverse-'))
  try{await serve(await makeFixture(dir),exercise)}
  finally{await rm(dir,{force:true,recursive:true})}
}
main().catch(error=>{console.error(error);process.exitCode=1})
