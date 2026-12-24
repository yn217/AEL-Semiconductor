// Browser-only measurements. The release gate independently checks scope,
// fixture size, trial count and thresholds. Smoke runs cannot pass that gate.
import {hasVisibleSourcePaint} from '/rendering/source-paint.mjs'

const frame=document.querySelector('iframe'),status=document.querySelector('#status')
frame.style.width='1920px';frame.style.height='1080px'
const smoke=new URLSearchParams(location.search).has('smoke')
const count=smoke?2:30
if(!smoke)document.body.classList.add('release-measuring')
const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms))
let visibilityLost=document.visibilityState!=='visible'
let viewportLost=false
document.addEventListener('visibilitychange',()=>{if(document.visibilityState!=='visible')visibilityLost=true})
function frameFullyVisible(){
  const r=frame.getBoundingClientRect()
  return r.left>=0&&r.top>=0&&r.right<=innerWidth&&r.bottom<=innerHeight&&
    r.width===1920&&r.height===1080
}
window.addEventListener('resize',()=>{
  if(!smoke&&(!frameFullyVisible()||devicePixelRatio!==1))viewportLost=true
})
function requireVisible(){
  if(visibilityLost||document.visibilityState!=='visible')throw Error('Foreground tab required')
  if(!smoke&&(viewportLost||!frameFullyVisible()||devicePixelRatio!==1))
    throw Error('1920×1080 visible viewport and DPR 1 required')
}
async function calibrate(win){
  const intervals=[]
  await new Promise((resolve,reject)=>{
    const timer=setTimeout(()=>reject(Error('Frame calibration timeout')),10000)
    let previous
    function tick(time){
      if(previous!==undefined)intervals.push(time-previous)
      previous=time
      if(intervals.length===8){clearTimeout(timer);resolve()}
      else win.requestAnimationFrame(tick)
    }
    win.requestAnimationFrame(tick)
  })
  return intervals
}
async function until(test,label,timeout=60000){
  const end=performance.now()+timeout
  while(performance.now()<end){
    requireVisible()
    const result=test()
    if(result)return result
    await wait(20)
  }
  throw Error(label+' timeout')
}
async function fresh(){
  const loaded=new Promise(resolve=>frame.addEventListener('load',resolve,{once:true}))
  frame.src='/?metrics=1'
  await loaded
  const win=frame.contentWindow,doc=frame.contentDocument
  await until(()=>win.performance.getEntriesByName('sael-interactive-ready','mark')[0],'Interactive')
  return {win,doc}
}
function visibleRow(pane,row){
  if(!pane||!row)return false
  const a=pane.getBoundingClientRect(),b=row.getBoundingClientRect()
  return a.width>0&&a.height>0&&b.bottom>a.top&&b.top<a.bottom
}
function trial(elapsedMs,correctness){return {state:correctness?'success':'unverified',elapsedMs,correctness}}
function visibleSpecPaint(pane){
  if(hasVisibleSourcePaint(pane))return true
  const bounds=pane.getBoundingClientRect()
  return [...pane.querySelectorAll('.md-rendered[data-linked="1"] mark')].some(mark=>
    [...mark.getClientRects()].some(r=>r.width&&r.height&&r.right>bounds.left&&r.left<bounds.right&&r.bottom>bounds.top&&r.top<bounds.bottom))
}
async function selection(win,doc,id){
  const select=doc.querySelector('#jump')
  const result=await new Promise((resolve,reject)=>{
    const start=performance.now(),seen=new Set()
    const timeout=setTimeout(()=>finish(Error('Selection timeout '+id+' panes='+[...seen].join(','))),15000)
    function finish(error){
      clearTimeout(timeout);win.removeEventListener('sael:pane-rendered',on)
      if(error)reject(error);else resolve(trial(performance.now()-start,true))
    }
    function on({detail}){
      if(detail.requirementId!==id||!detail.hydrated||detail.windowMove)return
      if(detail.pane==='spec'&&detail.linked&&visibleSpecPaint(doc.querySelector('#spec')))seen.add('spec')
      if(detail.pane==='rtl'&&detail.painted&&hasVisibleSourcePaint(doc.querySelector('#rtl')))seen.add('rtl')
      if(seen.size===2&&select.value===id)finish()
    }
    win.addEventListener('sael:pane-rendered',on)
    select.value=id;select.dispatchEvent(new win.Event('change',{bubbles:true}))
  })
  return result
}
async function openFile(win,doc,index){
  const suffix=String(index).padStart(2,'0')
  const filename='open-'+suffix+'.sv', artifactId='ART-SCALE-OPEN-'+suffix
  if(doc.querySelector('[data-source-artifact="'+artifactId+'"]'))
    throw Error('Target already displayed: '+artifactId)
  const open=[...doc.querySelectorAll('#spec-tabs button')].find(b=>b.textContent==='＋ ファイル')
  if(!open)throw Error('File picker unavailable')
  open.click()
  const picker=doc.querySelector('dialog[aria-label="左ペインのファイルを開く"]'),input=picker.querySelector('input')
  input.value=filename;input.dispatchEvent(new win.Event('input',{bubbles:true}))
  const result=await until(()=>[...picker.querySelectorAll('[data-results] button')]
    .find(b=>b.textContent.includes(filename)),'File search')
  return await new Promise((resolve,reject)=>{
    const start=performance.now()
    const timer=setTimeout(()=>finish(Error('File paint timeout')),15000)
    function finish(error){
      clearTimeout(timer);win.removeEventListener('sael:pane-rendered',on)
    if(error)reject(error);else resolve({...trial(performance.now()-start,true),
      artifactId,applicationWarm:true,targetPreviouslyOpened:false})
    }
    function on({detail}){
      if(detail.pane!=='spec'||detail.artifact!==artifactId||detail.windowMove||!detail.hydrated)return
      const pane=doc.querySelector('#spec')
      if(visibleRow(pane,pane.querySelector('[data-source-line="1"][data-source-artifact="'+artifactId+'"]')))finish()
    }
    win.addEventListener('sael:pane-rendered',on);result.click()
  })
}
const metrics={
  B01:{marker:'navigation_to_interactive',cache:'published_index',trials:[]},
  B02:{marker:'selection_to_both_panes_paint',cache:'warm',trials:[]},
  B03:{marker:'open_to_target_line_paint',cache:'uncached_source',trials:[]}
}
let meta,frameIntervals=[],error=null
try{
  // Indexing can take minutes for the scale fixture. B01 measures the
  // published index, so wait for publication before navigating the iframe.
  const deadline=performance.now()+600000
  while(true){
    requireVisible()
    const state=await (await fetch('/api/status')).json()
    if(state.snapshotId&&!state.indexing)break
    if(state.problem&&!state.indexing)throw Error('Index publication failed')
    if(performance.now()>deadline)throw Error('Index publication timeout')
    status.textContent='索引公開待ち'
    await wait(1000)
  }
  meta=await (await fetch('/release-benchmark-meta')).json()
  for(let i=0;i<count;i++){
    const {win,doc}=await fresh()
    if(i===0){
      frameIntervals=await calibrate(win)
      const median=[...frameIntervals].sort((a,b)=>a-b)[3]
      if(median>100)throw Error('Frame cadence too slow: '+median.toFixed(1)+' ms')
    }
    const mark=win.performance.getEntriesByName('sael-interactive-ready','mark')[0]
    const correct=!!doc.querySelector('#spec [data-linked="1"]')&&!!doc.querySelector('#rtl [data-linked="1"]')
    metrics.B01.trials.push(trial(mark.startTime,correct))
    status.textContent='B01 '+(i+1)+' / '+count
  }
  {
    const {win,doc}=await fresh()
    const select=doc.querySelector('#jump')
    const ids=[...select.options].map(o=>o.value).filter(id=>id.startsWith('REQ-SCALE-')).slice(0,count+1)
    if(ids.length<count+1||doc.querySelector('#follow').getAttribute('aria-pressed')!=='true')
      throw Error('Approved selection fixture unavailable')
    for(const id of ids.slice(1))await selection(win,doc,id)
    for(let i=0;i<count;i++){
      metrics.B02.trials.push(await selection(win,doc,ids[i]))
      status.textContent='B02 '+(i+1)+' / '+count
    }
  }
  {
    // Keep the app running after B02. Each trial opens a distinct source
    // for the first time, with the application and index already warm.
    const {win,doc}=await fresh()
    for(const id of [...doc.querySelector('#jump').options].map(o=>o.value)
      .filter(id=>id.startsWith('REQ-SCALE-')).slice(0,2))await selection(win,doc,id)
    for(let i=0;i<count;i++){
      metrics.B03.trials.push(await openFile(win,doc,i+1))
      status.textContent='B03 '+(i+1)+' / '+count
    }
  }
  const end=await (await fetch('/release-benchmark-meta')).json()
  requireVisible()
  if(JSON.stringify(meta)!==JSON.stringify(end))throw Error('Benchmark context changed')
}catch(e){error=String(e.message)}
const report={...meta,browser:navigator.userAgent,viewport:[frame.clientWidth,frame.clientHeight],
  hostViewport:[innerWidth,innerHeight],frameFullyVisible:frameFullyVisible(),
  devicePixelRatio:frame.contentWindow.devicePixelRatio,frameIntervals,metrics,smoke,error,
  scope:'Synthetic scale fixture; B03 uses distinct first-open browser sources in a warm app; server and OS caches may be warm.'}
document.querySelector('#result').textContent=JSON.stringify(report,null,2)
status.textContent=error?'計測失敗 '+error:'計測完了'
document.body.classList.add('finished')
await fetch('/benchmark-result',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(report)})
