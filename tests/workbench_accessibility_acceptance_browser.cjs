// docs/78: real fixture, keyboard, accessibility tree and fault checks.
const assert=require('node:assert/strict')
const {spawn}=require('node:child_process')
const {cp,mkdtemp,rm}=require('node:fs/promises')
const {tmpdir}=require('node:os')
const {resolve,join}=require('node:path')
const {createInterface}=require('node:readline')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')
const root=resolve(__dirname,'..')

async function run(){
  const temp=await mkdtemp(join(tmpdir(),'sael-a11y-'))
  let server,browser,lines
  try{
    const project=join(temp,'fixture')
    await cp(join(root,'examples/sync_fifo'),project,{recursive:true,
      filter:p=>!['.sael-cache','.sael-workbench'].includes(p.split(/[\\/]/).at(-1))})
    server=spawn(process.env.AEL_PYTHON||'python',['-u','-c','import sys; from serve import run; run(sys.argv[1],0)',project],{cwd:root})
    lines=createInterface({input:server.stdout})
    const url=await new Promise((ok,fail)=>{
      const timer=setTimeout(()=>fail(Error('Server startup timed out')),60000)
      server.once('error',fail)
      lines.on('line',l=>{const m=l.match(/http:\/\/127\.0\.0\.1:\d+\//);if(m){clearTimeout(timer);ok(m[0])}})
    })
    browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']})
    const page=await browser.newPage({viewport:{width:1920,height:1080}}), log=[],errors=[]
    page.on('pageerror',e=>errors.push(e.message))
    await page.goto(url)
    await page.locator('#spec .raw').first().waitFor()
    const sampleText=()=>page.evaluate(()=>{
      const bg=el=>{for(let e=el;e;e=e.parentElement){const c=getComputedStyle(e).backgroundColor
        if(!/rgba?\(.*,\s*0\)$/.test(c)&&c!=='transparent')return c}return getComputedStyle(document.body).backgroundColor}
      const seen=new Set(),out=[]
      for(const el of document.querySelectorAll('body *')){
        if(![...el.childNodes].some(n=>n.nodeType===3&&n.textContent.trim()))continue
        const r=el.getBoundingClientRect(),s=getComputedStyle(el)
        if(!r.width||!r.height||s.visibility==='hidden'||s.opacity==='0')continue
        const key=s.color+'|'+bg(el)
        if(seen.has(key))continue
        seen.add(key);out.push([el.tagName+'.'+el.className,s.color,bg(el)])
      }
      return out
    })
    const selected=()=>page.locator('#jump').inputValue()
    const waitId=id=>page.waitForFunction(id=>document.querySelector('#jump')?.value===id,id)
    async function search(id){
      await page.keyboard.press('Control+p')
      const input=page.locator('#quick-open input[type=search]')
      await input.waitFor();await page.keyboard.press('Control+a');await page.keyboard.type(id)
      await page.locator('#quick-open [data-results] button').filter({hasText:id}).first().waitFor()
      await page.keyboard.press('Enter');await waitId(id);log.push(['search',id])
    }
    // A11Y-D01 / GUI-78-03: keyboard-only navigation and history.
    await search('REQ-FIFO-003-A')
    await page.keyboard.press('Control+Alt+1')
    assert.ok(await page.evaluate(()=>!!document.activeElement.closest('#spec')))
    log.push(['spec',await selected()])
    await page.keyboard.press('Control+Alt+2')
    assert.ok(await page.evaluate(()=>!!document.activeElement.closest('#rtl,#verification')))
    log.push(['rtl',await selected()])
    await page.keyboard.press('F8')
    await page.waitForTimeout(300);log.push(['related',await selected()])
    await search('REQ-FIFO-005')
    await page.keyboard.press('Alt+ArrowLeft');await waitId('REQ-FIFO-003-A');log.push(['back',await selected()])
    assert.equal(log.at(-1)[1],'REQ-FIFO-003-A')
    // A11Y-D02: popup returns focus to the search opener or previous control.
    await page.keyboard.press('Control+p');await page.locator('#quick-open').waitFor()
    await page.keyboard.press('Escape');await page.locator('#quick-open').waitFor({state:'hidden'})
    assert.equal(await page.evaluate(()=>document.activeElement.tagName==='BODY'||!!document.activeElement.closest('#quick-open')),false)
    // A11Y-D03: composition must not invoke history; the same key outside IME does.
    await search('REQ-FIFO-005')
    const ime=async composing=>page.evaluate(composing=>document.body.dispatchEvent(new KeyboardEvent('keydown',
      {key:'ArrowLeft',altKey:true,isComposing:composing,keyCode:composing?229:37,bubbles:true,cancelable:true})),composing)
    await ime(true);await page.waitForTimeout(150);assert.equal(await selected(),'REQ-FIFO-005')
    await ime(false);await waitId('REQ-FIFO-003-A');log.push(['back',await selected()])
    // A11Y-D04 and D05: divider and selected state expose non-colour cues.
    await page.locator('#right-kind').selectOption('pattern')
    const grid=page.locator('#verification table[role=grid]');await grid.waitFor()
    const separator=page.locator('#verification [role=separator]'), before=Number(await separator.getAttribute('aria-valuenow'))
    await separator.focus();await page.keyboard.press('ArrowDown')
    assert.equal(Number(await separator.getAttribute('aria-valuenow')),before+5)
    assert.ok(await separator.getAttribute('aria-valuetext'))
    assert.equal(await grid.locator('tbody tr[aria-selected=true]').count(),1)
    // GUI-78-04 / D06: actual viewport, theme and zoom, measured token contrast.
    const luminance=hex=>{
      const n=parseInt(hex.slice(1),16),c=[n>>16,(n>>8)&255,n&255].map(v=>{v/=255;return v<=.04045?v/12.92:((v+.055)/1.055)**2.4})
      return .2126*c[0]+.7152*c[1]+.0722*c[2]
    }
    const ratio=(a,b)=>{const x=luminance(a),y=luminance(b);return (Math.max(x,y)+.05)/(Math.min(x,y)+.05)}
    const parseColor=s=>{
      const values=(s.match(/[\d.]+/g)||[]).map(Number)
      if(s.startsWith('color(srgb '))for(let i=0;i<3;i++)values[i]*=255
      return values
    }
    const rgbLum=rgb=>{
      const c=rgb.slice(0,3).map(v=>{v/=255;return v<=.04045?v/12.92:((v+.055)/1.055)**2.4})
      return .2126*c[0]+.7152*c[1]+.0722*c[2]
    }
    async function checkTextContrast(){
      const rows=await sampleText()
      assert.ok(rows.length>3)
      const failures=rows.filter(([,fg,bg])=>{
        const f=parseColor(fg),b=parseColor(bg),alpha=f[3]??1
        const x=rgbLum(f.slice(0,3).map((v,i)=>v*alpha+b[i]*(1-alpha))),y=rgbLum(b)
        return (Math.max(x,y)+.05)/(Math.min(x,y)+.05)<4.5
      })
      assert.deepEqual(failures,[],'visible text contrast below 4.5:1')
    }
    for(const [width,height] of [[1280,720],[1920,1080],[2560,1440]]){
      await page.setViewportSize({width,height})
      for(const light of [true,false])for(const zoom of [1,1.25,1.5]){
        const colors=await page.evaluate(({light,zoom})=>{
          document.body.classList.toggle('light',light);document.documentElement.style.zoom=String(zoom)
          const s=getComputedStyle(document.body)
          return ['--text-primary','--text-secondary','--surface-canvas','--surface-panel','--surface-subtle'].map(k=>s.getPropertyValue(k).trim())
        },{light,zoom})
        for(const fg of colors.slice(0,2))for(const bg of colors.slice(2))assert.ok(ratio(fg,bg)>=4.5,`${fg}/${bg}`)
        if(zoom===1)await checkTextContrast()
        assert.equal(await grid.locator('tbody tr[aria-selected=true]').count(),1)
        const overflow=await page.evaluate(()=>({width:document.documentElement.scrollWidth,client:document.documentElement.clientWidth,
          open:[...document.querySelectorAll('details[open]')].map(e=>e.textContent.slice(0,25)),
          elements:[...document.querySelectorAll('body *')].filter(e=>e.getBoundingClientRect().right>innerWidth+1).slice(0,12).map(e=>[e.tagName+'#'+e.id+'.'+e.className,e.getBoundingClientRect().right,getComputedStyle(e).display])}))
        assert.ok(overflow.width<=overflow.client+1,JSON.stringify({width,height,light,zoom,...overflow}))
      }
    }
    // D07: inspect the browser's accessibility tree, including named tabs and error region.
    const cdp=await page.context().newCDPSession(page)
    const ax=await cdp.send('Accessibility.getFullAXTree')
    assert.ok(ax.nodes.some(n=>n.role?.value==='tab'))
    assert.ok(ax.nodes.some(n=>n.role?.value==='grid'))
    assert.equal(await page.locator('#notice').getAttribute('role'),'alert')
    // Faults must be detected by the same observable checks.
    const checkDivider=async()=>assert.ok(await separator.getAttribute('aria-valuetext'))
    const checkSelection=async()=>assert.equal(await grid.locator('tbody tr[aria-selected=true]').count(),1)
    await checkDivider();await checkSelection()
    await page.evaluate(()=>document.querySelector('#verification [role=separator]').removeAttribute('aria-valuetext'))
    await assert.rejects(checkDivider)
    await page.evaluate(()=>document.querySelector('#verification tr[aria-selected=true]').removeAttribute('aria-selected'))
    await assert.rejects(checkSelection)
    assert.deepEqual(errors,[]);assert.equal(log.at(-1)[0],'back')
    console.log('accessibility acceptance: PASS',JSON.stringify(log))
  }finally{
    if(browser)await browser.close()
    lines?.close()
    if(server&&server.exitCode===null&&!server.killed)await new Promise(ok=>{server.once('exit',ok);server.kill()})
    await rm(temp,{recursive:true,force:true})
  }
}
run().catch(e=>{console.error(e);process.exitCode=1})
