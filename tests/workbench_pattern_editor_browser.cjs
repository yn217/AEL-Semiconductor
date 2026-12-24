/** docs/68 §6.1: PatternEditor layout judged by DOM, selected id and jump log (isolated inline fixture). */
const assert=require('node:assert/strict')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')
const {spawn}=require('node:child_process')
const {createInterface}=require('node:readline')
const {resolve}=require('node:path')

const pattern={kind:'VerificationPattern',id:'VP-X-01',viewpoints:['VP-A'],profiles:['default'],method:'simulation',revision:2,
  preconditions:[{id:'PC-1',text:'reset released'}],
  stimulus:[{id:'ST-01',event:'push',action:'wr_en=1',repeat:2},{id:'ST-02',event:'pop',action:'rd_en=1'}],
  expected:[{id:'CP-01',stimulusRef:'ST-01',timing:'next cycle',expected:'count=1',observables:['count'],obligationRefs:['OB-1']},
    {id:'CP-02',stimulusRef:'ST-99',timing:'',expected:'',observables:[],obligationRefs:[]},
    {id:'CP-03',timing:'same cycle',expected:'empty=1',observables:['empty'],obligationRefs:[]}]}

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
    await page.evaluate(async pat=>{
      const m=await import('/pattern-editor.mjs')
      window.jumpLog=[]
      const left=document.createElement('div');left.id='left';left.style.cssText='height:50px;overflow:auto'
      left.innerHTML='<div style="height:2000px">spec</div>';left.scrollTop=123;document.body.append(left)
      for(const [id,opts] of [['ok',{profileId:'default',approval:'approved',checkers:{'CP-01':'linked'}}],
        ['prof',{profileId:'other'}],['unk',{}]]){
        const host=document.createElement('div');host.id=id;document.body.append(host)
        m.renderPatternEditor(host,m.buildPatternEditorModel(pat,opts),{onJump:r=>window.jumpLog.push(r)})
      }
    },pattern)
    const f=(root,name)=>page.locator(`#${root} [data-part="header"] [data-field="${name}"]`).innerText()
    assert.equal(await page.locator('#ok [data-part="header"] strong').innerText(),'VP-X-01')
    assert.equal(await f('ok','観点'),'観点: VP-A')
    assert.equal(await f('ok','profile'),'profile: default')
    assert.equal(await f('ok','method'),'method: simulation')
    assert.equal(await f('ok','承認状態'),'承認状態: approved')
    assert.equal(await f('unk','承認状態'),'承認状態: 未判定')
    assert.equal(await page.locator('#ok [data-part="preconditions"]').evaluate(d=>d.tagName),'DETAILS')
    assert.equal(await page.locator('#ok [data-part="preconditions"]').getAttribute('open'),null)
    assert.equal(await page.locator('#ok table[data-kind="step"] tr[data-id]').count(),2)
    assert.equal(await page.locator('#ok table[data-kind="checkpoint"] tr[data-id]').count(),3)
    assert.match(await page.locator('#ok table[data-kind="step"] tr[data-id="ST-02"]').innerText(),/未判定/)
    const cp=id=>page.locator(`#ok table[data-kind="checkpoint"] tr[data-id="${id}"]`)
    assert.match(await cp('CP-01').innerText(),/linked/)
    assert.match(await cp('CP-02').innerText(),/TBD/)
    assert.match(await cp('CP-02').innerText(),/未判定/)
    assert.match(await cp('CP-03').innerText(),/未判定/)
    // profile difference: warning only when profile known and different
    assert.equal(await page.locator('#prof [data-part="header"] p').count(),1)
    assert.equal(await page.locator('#ok [data-part="header"] p').count(),0)
    assert.equal(await page.locator('#unk [data-part="header"] p').count(),0)
    // selection and detail
    assert.match(await page.locator('#ok [data-part="detail"]').innerText(),/行を選択/)
    await page.locator('#ok table[data-kind="step"] tr[data-id="ST-01"] button').click()
    await cp('CP-01').locator('button').click()
    assert.equal(await page.locator('#ok [aria-selected="true"]').count(),1)
    assert.equal(await cp('CP-01').getAttribute('aria-selected'),'true')
    assert.match(await page.locator('#ok [data-part="detail"]').innerText(),/CP-01/)
    // field jumps carry ids only; typing/selecting never scrolls the left pane
    await page.locator('#ok [data-part="detail"] div',{hasText:/^expected:/}).getByRole('button',{name:'SVA'}).click()
    await page.locator('#ok [data-part="detail"] div',{hasText:/^timing:/}).getByRole('button',{name:'原文'}).click()
    assert.deepEqual(await page.evaluate(()=>window.jumpLog),[
      {patternId:'VP-X-01',kind:'checkpoint',rowId:'CP-01',field:'expected',target:'sva'},
      {patternId:'VP-X-01',kind:'checkpoint',rowId:'CP-01',field:'timing',target:'source'}])
    assert.equal(await page.locator('#left').evaluate(e=>e.scrollTop),123)
    console.log('pattern editor browser ok')
  }finally{
    if(browser)await browser.close()
    if(server)server.kill()
  }
}
run().catch(e=>{console.error(e);process.exit(1)})
