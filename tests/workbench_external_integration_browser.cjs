/** Isolated browser test of the diagram overlay and timing draft views. */
const assert=require('node:assert/strict'), http=require('node:http'), fs=require('node:fs'), path=require('node:path')
const {execFileSync}=require('node:child_process')
let playwright
try{playwright=require(process.env.PLAYWRIGHT_MODULE||'playwright')}
catch{playwright=require(execFileSync('python',['-c',
  'import pathlib,playwright; print(pathlib.Path(playwright.__file__).parent / "driver" / "package")'],{encoding:'utf8'}).trim())}
const root=path.join(__dirname,'..','viewer'), requests=[]
const html=`<!doctype html><meta charset="utf-8"><main></main><script type="module">
import {mountExternalViews} from '/view.mjs'
mountExternalViews(document.querySelector('main'),{request:fetch,getContext:()=>({snapshotId:'a'.repeat(64),profileId:'P',session:'test'})})
</script>`
const server=http.createServer(async(req,res)=>{
  const url=new URL(req.url,'http://localhost');requests.push({path:url.pathname,session:req.headers['x-sael-session']})
  if(url.pathname==='/'){res.setHeader('content-type','text/html');return res.end(html)}
  if(url.pathname==='/view.mjs'){
    res.setHeader('content-type','text/javascript');return res.end(fs.readFileSync(path.join(root,'features/external-integration-views.mjs')))
  }
  res.setHeader('content-type','application/json')
  if(url.pathname.startsWith('/api/v1/diagram/'))return res.end(JSON.stringify({mapped:['u0'],stale:false,
    svg:'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 50"><rect id="u0" x="10" y="10" width="30" height="20"/></svg>'}))
  if(url.pathname==='/api/v1/waveform/timing-binding'&&req.method==='POST'){
    let body='';for await(const chunk of req)body+=chunk
    const data=JSON.parse(body);requests.push({binding:data})
    return res.end(JSON.stringify({status:'ok',domainId:data.request.domainId,signals:[{waveSignalId:1}],start:'10',end:'20'}))
  }
  if(url.pathname.startsWith('/api/v1/waveform/'))return res.end(JSON.stringify({state:'ready',signals:[{name:'top.sig',changes:[['10','1']]}]}))
  res.statusCode=404;res.end('{}')
})
async function main(){
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));let browser
  try{
    browser=await playwright.chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']})
    const page=await browser.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message))
    await page.goto('http://127.0.0.1:'+server.address().port+'/')
    await page.getByLabel('登録済み図 ID').fill('DIAGRAM-1')
    await page.getByLabel('強調する要素 ID').fill('u0,ghost')
    await page.getByRole('button',{name:'図を取得'}).click()
    await page.getByText('図を表示しました。').waitFor()
    await page.getByRole('button',{name:'別レイヤーで強調'}).click()
    await page.getByText(/未対応 ghost/).waitFor()
    assert.equal(await page.locator('svg.overlay rect').count(),1)
    assert.equal(await page.locator('svg:not(.overlay) #u0').count(),1)
    await page.getByLabel('登録済み VCD ID').fill('VCD-1')
    await page.getByLabel('Domain ID').fill('clkA')
    await page.getByLabel('信号 ID').fill('S1')
    await page.getByLabel('開始 cycle').fill('1');await page.getByLabel('終了 cycle').fill('2')
    await page.getByLabel('期待値').fill('1')
    await page.getByRole('button',{name:'期待値を下書きに追加'}).click()
    await page.getByText(/期待 · clkA \/ S1 cycle 1/).waitFor()
    await page.getByLabel('版固定の timing binding JSON').fill(JSON.stringify({timingId:'T',sourceRevision:'R',contentHash:'H'}))
    await page.getByRole('button',{name:'実測波形を照合取得'}).click()
    await page.getByText(/実測 · clkA/).waitFor()
    assert.equal(requests.find(r=>r.binding).binding.request.domainId,'clkA')
    assert.ok(requests.filter(r=>r.path?.startsWith('/api/')).every(r=>r.session==='test'))
    assert.deepEqual(errors,[])
  }finally{if(browser)await browser.close();await new Promise(resolve=>server.close(resolve))}
}
main().catch(error=>{console.error(error);process.exitCode=1})
