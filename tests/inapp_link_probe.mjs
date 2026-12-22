const checks=[]
const params=new URLSearchParams(location.search)
if(params.has('rtlRangeProbe')&&!params.has('seeded')){
  const snapshot=await (await fetch('/api/snapshot')).json()
  localStorage.setItem(`sael:last-rtl-job:${snapshot.projectId}:${snapshot.profileId}`,
    JSON.stringify({jobId:'JOB-RANGE-PROBE',snapshotId:snapshot.snapshotId}))
  params.set('seeded','1')
  location.replace(location.pathname+'?'+params.toString())
  await new Promise(()=>{})
}
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms))
async function wait(test,label){
  const end=performance.now()+30000
  while(performance.now()<end){if(test()){checks.push({check:label,passed:true});return}await pause(50)}
  throw Error(label)
}
try{
  await wait(()=>innerWidth>0&&innerHeight>0,'Browser viewport ready')
  await wait(()=>document.querySelector('#jump option'),'Workbench ready')
  const {createIntervalWindow}=await import('/rendering/interval-window.mjs')
  let reads=0
  const index=createIntervalWindow(Array.from({length:100000},(_,ordinal)=>({
    get start(){reads++;return 100000-ordinal},end:100001,ordinal
  })))
  reads=0
  const visible=[]
  for(const row of index.iterate(100000,100000)){
    visible.push(row.ordinal)
    if(visible.length===8)break
  }
  if(reads>=500||visible.join()!=='0,1,2,3,4,5,6,7')throw Error('Dense interval lookup')
  checks.push({check:'Dense interval lookup',passed:true})
  await document.fonts.ready
  const {sourceRangePoint,invalidateSourceRange}=await import('/rendering/trace-edges.mjs')
  const row=document.createElement('div')
  row.dataset.sourceLine='1'
  row.style.cssText='position:fixed;top:10px;left:10px;display:block;white-space:pre;pointer-events:none;z-index:99999'
  const segment=document.createElement('span')
  segment.dataset.sourceStart='2';segment.textContent='日😀x';row.append(segment)
  document.body.append(row)
  let scans=0
  const query=row.querySelectorAll.bind(row)
  row.querySelectorAll=(...args)=>{scans++;return query(...args)}
  const span={startLine:1,startColumn:4,endLine:1,endColumn:5}
  const bounds={left:0,top:0,right:innerWidth,bottom:innerHeight}
  const first=sourceRangePoint(row,span,bounds,'right')
  const second=sourceRangePoint(row,span,bounds,'right')
  if(!first||Math.abs(first.x-(second?.x??Infinity))>1||scans!==1)
    throw Error('Mapped geometry reused · '+JSON.stringify({first,second,scans,
      rect:row.getBoundingClientRect().toJSON(),bounds,text:segment.getBoundingClientRect().toJSON()}))
  checks.push({check:'Mapped geometry reused',passed:true})
  row.classList.add('selected')
  segment.classList.add('highlight')
  const selected=sourceRangePoint(row,span,bounds,'right')
  if(scans!==1||Math.abs(selected.x-first.x)>1)throw Error('Selection rebuilt source coordinates')
  checks.push({check:'Selection styling preserves source index',passed:true})
  segment.textContent='日😀xyz'
  sourceRangePoint(row,span,bounds,'right')
  if(scans!==2)throw Error('Mapped geometry invalidated')
  checks.push({check:'Mapped geometry invalidated',passed:true})
  invalidateSourceRange(row);row.remove()
  const theme=document.querySelector('#theme'), original=document.body.classList.contains('light')
  theme.click()
  await wait(()=>document.body.classList.contains('light')!==original,'Alternate theme displayed')
  theme.click()
  await wait(()=>document.body.classList.contains('light')===original,'Original theme restored')
  const {setupSourceLocations}=await import('/features/spec-rtl/source-location.mjs')
  const host=document.createElement('div'),pane=document.createElement('div')
  host.style.cssText='position:fixed;top:0;left:0;width:100px;z-index:99999'
  pane.style.cssText='height:40px;overflow:auto;display:block;flex:none'
  for(let i=1;i<=20;i++){
    const row=document.createElement('div');row.dataset.sourceLine=String(i);row.style.height='20px';pane.append(row)
  }
  host.append(pane);document.body.append(host)
  const view={art:'RTL',first:1,rows:Array(20)},anchor={artifact:'RTL',snapshot:{span:{startLine:15}}}
  let revealed=false
  const locations=setupSourceLocations({rtl:pane},()=>view,()=>{revealed=true;pane.scrollTop=280})
  try{
    locations.set('rtl',anchor)
    const button=host.querySelector('button')
    await wait(()=>!button.hidden&&button.textContent.includes('↓'),'Selected range below viewport')
    button.click()
    await wait(()=>revealed&&button.hidden,'Selected range revealed')
    pane.scrollTop=0
    await wait(()=>!button.hidden&&button.textContent.includes('↓'),'Offscreen indicator restored')
  }finally{locations.dispose();host.remove()}
  if(params.has('locationIntegrationProbe')){
    const jump=document.querySelector('#jump'),spec=document.querySelector('#spec')
    jump.value='REQ-FIFO-003-A';jump.dispatchEvent(new Event('change'))
    await wait(()=>spec.querySelector('[data-source-line]')&&document.querySelector('#status')?.textContent.includes('REQ-FIFO-003-A'),
      'Selected specification mounted')
    const indicator=spec.previousElementSibling
    if(!indicator?.classList.contains('source-location-jump'))throw Error('Specification indicator missing')
    spec.scrollTop=0
    await wait(()=>!indicator.hidden,'Selected specification outside viewport')
    indicator.click()
    await wait(()=>indicator.hidden&&jump.value==='REQ-FIFO-003-A','Specification selection restored')
  }
  if(params.has('keyboardSearchProbe')){
    const narrow=getComputedStyle(document.querySelector('#pane-switch')).display!=='none'
    const split=document.querySelector('#mobile-split'), opened=narrow&&split.getAttribute('aria-pressed')!=='true'
    if(opened)split.click()
    const kind=document.querySelector('#right-kind')
    if(kind.value!=='rtl'){kind.value='rtl';kind.dispatchEvent(new Event('change'))}
    const pane=document.querySelector('#rtl')
    await wait(()=>pane.querySelector('[data-source-line]'),'Keyboard RTL source available')
    pane.focus()
    if(document.activeElement!==pane)throw Error('Code pane focus unavailable')
    const event=new KeyboardEvent('keydown',{key:'f',ctrlKey:true,bubbles:true,cancelable:true})
    pane.dispatchEvent(event)
    const dialog=document.querySelector('#source-search[open]')
    if(!event.defaultPrevented||!dialog)throw Error('Keyboard source search unavailable')
    await wait(()=>dialog.querySelector('[role=status]')?.textContent.includes('sync_fifo.sv'),'Focused RTL search selected')
    const input=dialog.querySelector('form > label input[type=search]');input.value='rd_accept'
    input.dispatchEvent(new Event('input',{bubbles:true}))
    dialog.querySelector('form').requestSubmit()
    await wait(()=>dialog.querySelector('[data-results] button'),'Keyboard search results displayed')
    dialog.querySelector('[data-close]').click()
    if(opened)split.click()
  }
  if(params.has('leftCodeSelectionProbe')){
    const narrow=getComputedStyle(document.querySelector('#pane-switch')).display!=='none'
    if(narrow&&document.querySelector('#mobile-split').getAttribute('aria-pressed')!=='true')document.querySelector('#mobile-split').click()
    const add=[...document.querySelectorAll('#spec-tabs button')].find(b=>b.textContent.includes('ファイル'))
    if(!add)throw Error('Left file picker unavailable')
    add.click()
    const picker=document.querySelector('dialog[open][aria-label="左ペインのファイルを開く"]')
    if(!picker)throw Error('Left file picker unavailable')
    const file=()=>[...picker.querySelectorAll('[data-results] button')].find(b=>b.textContent.includes('sync_fifo.sv'))
    await wait(file,'Left RTL file available');file().click()
    const row=()=>document.querySelector('#spec .row[data-source-line="27"]')
    await wait(row,'Left RTL source displayed')
    const walker=document.createTreeWalker(row(),NodeFilter.SHOW_TEXT)
    let node
    while((node=walker.nextNode())&&(node.parentElement.closest('.num')||node.data.trim().length<4)){}
    if(!node)throw Error('Left RTL source text unavailable')
    const range=document.createRange();range.selectNodeContents(node)
    const selection=window.getSelection();selection.removeAllRanges();selection.addRange(range)
    const action=document.querySelector('#spec-selection')
    if(action.hidden||!action.textContent.includes('比較元'))throw Error('Left code selection action unavailable')
    action.click()
    const dialog=document.querySelector('dialog[open][aria-label="選択範囲の関連"]')
    await wait(()=>dialog?.textContent.includes('ANC-RTL-RD-ACCEPT')||
      dialog?.textContent.includes('ANC-RTL-RD-GUARD'),'Left RTL anchor resolved')
    selection.removeAllRanges();dialog.querySelector('header button').click()
  }
  if(params.has('edgeScrollProbe')){
    const jump=document.querySelector('#jump')
    jump.value='REQ-FIFO-003-A';jump.dispatchEvent(new Event('change'))
    await wait(()=>document.querySelector('#status')?.textContent.includes('REQ-FIFO-003-A'),'Trace requirement selected')
    const pane=document.querySelector('#rtl'),originalFetch=window.fetch
    const narrow=getComputedStyle(document.querySelector('#pane-switch')).display!=='none'
    const split=document.querySelector('#mobile-split'), opened=narrow&&split.getAttribute('aria-pressed')!=='true'
    if(opened)split.click()
    const kind=document.querySelector('#right-kind')
    if(kind.value!=='rtl'){kind.value='rtl';kind.dispatchEvent(new Event('change'))}
    const candidate=document.querySelector('#candidate-preview')
    await wait(()=>!candidate.hidden,'RTL candidate action available')
    candidate.click()
    const originalStyle=pane.getAttribute('style')
    pane.style.cssText+=';height:160px;max-height:160px;overflow:auto;'
    await wait(()=>pane.querySelector('[data-source-line]')&&pane.clientHeight>0,'RTL pane visible')
    let held=false,aborted=false,replaced=false,release
    window.fetch=(input,options={})=>{
      if(!String(input).includes('/impact-edges/'))return originalFetch(input,options)
      if(!held){
        held=true
        return new Promise((resolve,reject)=>{
          release=()=>originalFetch(input,options).then(resolve,reject)
          const stop=()=>{aborted=true;reject(new DOMException('Aborted','AbortError'))}
          if(options.signal?.aborted)stop();else options.signal?.addEventListener('abort',stop,{once:true})
        })
      }
      replaced=true;return originalFetch(input,options)
    }
    try{
      const max=pane.scrollHeight-pane.clientHeight
      if(max<40)throw Error('RTL scroll range unavailable')
      pane.scrollTop=max;pane.dispatchEvent(new Event('scroll'))
      await wait(()=>held,'Previous trace request held')
      // The initial viewport may already be cached. Move to a third window
      // so this probe observes a fresh request after cancellation.
      pane.scrollTop=Math.floor(max/2);pane.dispatchEvent(new Event('scroll'))
      await new Promise(resolve=>setTimeout(resolve,200))
      if(aborted)throw Error('Scrolling aborted an in-flight trace request')
      release()
      await wait(()=>replaced,'Scrolled viewport refreshes after trace request')
    }finally{
      window.fetch=originalFetch
      if(originalStyle===null)pane.removeAttribute('style');else pane.setAttribute('style',originalStyle)
      if(opened)split.click()
    }
  }
  if(params.has('diagramProbe')){
    const button=[...document.querySelectorAll('#evidence-commands button')].find(b=>b.textContent==='回路図')
    if(!button)throw Error('Diagram command unavailable')
    button.click()
    await wait(()=>document.querySelector('.diagram-panel[open] [data-canvas] svg'),'Diagram SVG displayed')
    await wait(()=>document.querySelector('.diagram-panel [data-info]')?.textContent.includes('rev '),'Diagram revision displayed')
    document.querySelector('.diagram-panel [data-close]').click()
  }
  if(params.has('timingRegisteredProbe')){
    const button=[...document.querySelectorAll('#evidence-commands button')].find(b=>b.textContent==='Timing Chart')
    if(!button)throw Error('Timing command unavailable')
    button.click()
    const panel=document.querySelector('.wave-panel[open][aria-label="Timing Chart 読み取り"]')
    if(!panel)throw Error('Timing panel unavailable')
    const select=panel.querySelector('[data-registered]')
    if(![...select.options].some(o=>o.value==='ART-PROBE-TIMING'))throw Error('Registered chart unavailable')
    select.value='ART-PROBE-TIMING';select.dispatchEvent(new Event('change'))
    await wait(()=>panel.querySelector('[data-list] button'),'Registered chart loaded')
    await wait(()=>panel.querySelector('[data-status]')?.textContent.includes('probe.tcd.json'),'Chart revision displayed')
    const clock=[...panel.querySelectorAll('[data-list] button')].find(b=>b.textContent.includes('clk'))
    if(!clock)throw Error('Registered clock unavailable')
    clock.click()
    const cursor=panel.querySelector('[data-cursor]');cursor.value='1';cursor.dispatchEvent(new Event('change'))
    await wait(()=>panel.querySelector('[data-values]')?.textContent.includes('clk=0'),'Registered clock cursor displayed')
    panel.querySelector('[data-close]').click()
  }
  if(params.has('timingProbe')){
    const button=[...document.querySelectorAll('#evidence-commands button')].find(b=>b.textContent==='Timing Chart')
    if(!button)throw Error('Timing command unavailable')
    button.click()
    const panel=document.querySelector('.wave-panel[open][aria-label="Timing Chart 読み取り"]')
    if(!panel)throw Error('Timing panel unavailable')
    const input=panel.querySelector('[data-file]'), files=new DataTransfer()
    files.items.add(new File([JSON.stringify({formatVersion:2,signals:[
      {id:'req',name:'req',type:'binary',values:[{start:0,value:0},{start:4,value:1}]},
      {id:'clk',name:'clk',type:'clock',generator:{start:0,period:2,duty:.5,phase:0,initial:0,polarity:'positive'}},
      {id:'evt',name:'evt',type:'event',values:[{start:1,value:'rise'}]},
      {id:'note',type:'commentRow',title:'Note',body:'Example'}
    ]})],'probe.tcd',{type:'application/json'}))
    input.files=files.files;input.dispatchEvent(new Event('change'))
    await wait(()=>panel.querySelector('[data-list] button'),'Timing signal loaded')
    panel.querySelector('[data-list] button').click()
    await wait(()=>panel.querySelector('[data-chosen] button'),'Timing signal selected')
    const clock=[...panel.querySelectorAll('[data-list] button')].find(b=>b.textContent.includes('clk'))
    if(!clock)throw Error('Timing clock unavailable')
    clock.click()
    await wait(()=>panel.querySelector('[data-chosen]')?.textContent.includes('clk'),'Timing clock selected')
    const cursor=panel.querySelector('[data-cursor]')
    cursor.value='1';cursor.dispatchEvent(new Event('change'))
    await wait(()=>panel.querySelector('[data-values]')?.textContent.includes('clk=0'),'Timing cursor value displayed')
    const event=[...panel.querySelectorAll('[data-list] button')].find(b=>b.textContent.includes('evt'))
    if(!event)throw Error('Timing event unavailable')
    event.click()
    await wait(()=>panel.querySelector('[data-values]')?.textContent.includes('evt=rise'),'Timing event at cursor displayed')
    await wait(()=>!panel.querySelector('[data-notes]').hidden,'Timing notes displayed')
    panel.querySelector('[data-close]').click()
  }
  if(params.has('rtlRangeProbe')){
    document.querySelector('#ai-open').click()
    const section=()=>[...document.querySelectorAll('#task-dialog details')]
      .find(el=>el.querySelector('summary')?.textContent.includes('未処理範囲 123'))
    await wait(section,'Unprocessed range section restored')
    section().open=true
    await wait(()=>section()?.textContent.includes('RANGE-0 · bytes'),'First range page displayed')
    const next=[...section().querySelectorAll('button')].find(b=>b.textContent==='次へ')
    if(!next||next.disabled)throw Error('Range next page unavailable')
    next.click()
    await wait(()=>section()?.textContent.includes('RANGE-50 · bytes'),'Next range page displayed')
  }
}catch(error){checks.push({check:error.message,passed:false})}
const snapshot=await (await fetch('/api/snapshot')).json()
await fetch('/__probe/result',{method:'POST',headers:{'Content-Type':'application/json'},
  body:JSON.stringify({checks,passed:checks.every(c=>c.passed),viewport:[innerWidth,innerHeight],snapshotId:snapshot.snapshotId})})
