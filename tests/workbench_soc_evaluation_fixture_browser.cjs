/** Browser check of SoC scenario selection against the recorded fixture. */
const assert=require('node:assert/strict'), http=require('node:http'), fs=require('node:fs'), path=require('node:path')
const {execFileSync}=require('node:child_process')
let playwright
try{playwright=require(process.env.PLAYWRIGHT_MODULE||'playwright')}
catch{playwright=require(execFileSync('python',['-c',
  'import pathlib,playwright; print(pathlib.Path(playwright.__file__).parent / "driver" / "package")'],{encoding:'utf8'}).trim())}
const root=path.join(__dirname,'..'), requests=[]
const html=`<!doctype html><meta charset="utf-8"><style>body{font:16px sans-serif}dialog{max-width:800px}
body.dark,body.dark dialog{background:#18212b;color:#fff}</style>
<button id="open">SoC評価</button><script type="module">
import {setupSocEvaluation} from '/scenario.mjs'
setupSocEvaluation(document.querySelector('#open'),{request:fetch,snapshot:{snapshotId:'S'},profileId:'P'})
</script>`
const server=http.createServer((req,res)=>{
  const url=new URL(req.url,'http://localhost');requests.push(url.pathname+url.search)
  if(url.pathname==='/'){res.setHeader('content-type','text/html');return res.end(html)}
  if(url.pathname==='/scenario.mjs'){
    res.setHeader('content-type','text/javascript')
    return res.end(fs.readFileSync(path.join(root,'viewer/features/contracts/soc-evaluation-fixture.mjs')))
  }
  if(url.pathname==='/api/v1/soc-evaluation'){
    const kind=url.searchParams.get('kind')
    if(!['requirement-chain','multi-ip-impact','profile-change','stale-evidence'].includes(kind)){res.statusCode=400;return res.end()}
    const code='import json,sys;sys.path.insert(0,".");import soc_evaluation_fixture as f;print(json.dumps(f.scenario_for("examples/soc_eval",sys.argv[1])))'
    const data=JSON.parse(execFileSync('python',['-c',code,kind],{cwd:root,encoding:'utf8'}))
    res.setHeader('content-type','application/json');return res.end(JSON.stringify({snapshotId:'S',profileId:'P',data}))
  }
  res.statusCode=404;res.end()
})
async function main(){
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));let browser
  try{
    browser=await playwright.chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']})
    const page=await browser.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message))
    await page.goto('http://127.0.0.1:'+server.address().port+'/');await page.locator('#open').click()
    const dialog=page.locator('#soc-evaluation-view'), kind=dialog.locator('[data-soc-kind]')
    await dialog.locator('[data-soc-run]').click()
    await dialog.locator('p[data-soc-status]').getByText(/unknown/).waitFor()
    const record=dialog.locator('[data-soc-record]').first(), id=await record.getAttribute('data-soc-record')
    await record.getByRole('button').click()
    assert.equal(await dialog.locator('[data-soc-selected]').getAttribute('data-soc-selected'),id)
    assert.match(await dialog.getAttribute('data-soc-log'),new RegExp(id.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')))
    await kind.selectOption('multi-ip-impact');await dialog.locator('[data-soc-run]').click()
    await dialog.locator('p[data-soc-status]').getByText(/構造上/).waitFor()
    assert.match(await dialog.locator('[data-soc-body]').innerText(),/c_noc_cdc_req/)
    await kind.selectOption('stale-evidence');await dialog.locator('[data-soc-target]').fill('P2')
    await dialog.locator('[data-soc-run]').click();await dialog.locator('[data-soc-scenario="stale-evidence"]').waitFor()
    assert.equal(errors.length,0);assert.ok(requests.some(r=>r.includes('profile=P')))
    if(process.env.SOC_SCREENSHOT_DIR){
      fs.mkdirSync(process.env.SOC_SCREENSHOT_DIR,{recursive:true})
      for(const theme of ['dark','light']){
        await page.evaluate(dark=>document.body.classList.toggle('dark',dark),theme==='dark')
        await page.screenshot({path:path.join(process.env.SOC_SCREENSHOT_DIR,'soc-'+theme+'.png')})
      }
    }
  }finally{if(browser)await browser.close();await new Promise(resolve=>server.close(resolve))}
}
main().catch(error=>{console.error(error);process.exitCode=1})
