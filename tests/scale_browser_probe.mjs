import {summarizeSamples} from '/render-metrics.mjs'

const frame=document.querySelector('iframe'), status=document.querySelector('#status')
// Set the Workbench viewport independently of the host panel size.
frame.style.width='1920px';frame.style.height='1080px'
const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms))
async function startupBenchmark(){
  const rawMs=[]
  for(let i=0;i<30;i++){
    const loaded=new Promise(resolve=>frame.addEventListener('load',resolve,{once:true}))
    frame.src='/?metrics=1'
    await loaded
    const win=frame.contentWindow, deadline=Date.now()+60000
    let mark
    while(!(mark=win.performance.getEntriesByName('sael-interactive-ready','mark')[0])){
      if(Date.now()>deadline)throw Error('Interactive readiness timeout at sample '+i)
      await wait(20)
    }
    rawMs.push(mark.startTime)
    status.textContent='初期表示計測 '+rawMs.length+' / 30'
  }
  const snapshot=await (await fetch('/api/status')).json()
  return {operation:'B01-like navigation to hydrated two-pane readiness',snapshotId:snapshot.snapshotId,
    cacheMode:'fresh iframe application per sample; indexed server and browser caches may be warm',
    viewport:[frame.clientWidth,frame.clientHeight],devicePixelRatio,userAgent:navigator.userAgent,
    summary:summarizeSamples(rawMs),rawMs}
}
async function openBenchmark(){
  const rawMs=[]
  for(let i=0;i<30;i++){
    const loaded=new Promise(resolve=>frame.addEventListener('load',resolve,{once:true}))
    frame.src='/?metrics=1'
    await loaded
    const win=frame.contentWindow, doc=frame.contentDocument, deadline=Date.now()+60000
    while(!win.performance.getEntriesByName('sael-interactive-ready','mark').length||
      !doc.querySelector('#spec .raw')||!doc.querySelector('#spec-tabs button')){
      if(Date.now()>deadline)throw Error('Workbench readiness timeout')
      await wait(50)
    }
    const open=[...doc.querySelectorAll('#spec-tabs button')].find(b=>b.textContent==='＋ ファイル')
    if(!open)throw Error('File picker unavailable')
    open.click()
    const picker=doc.querySelector('dialog[aria-label="左ペインのファイルを開く"]')
    const input=picker.querySelector('input')
    input.value='short.sv';input.dispatchEvent(new win.Event('input',{bubbles:true}))
    let result
    while(!(result=[...picker.querySelectorAll('[data-results] button')].find(b=>b.textContent.includes('short.sv')))){
      if(Date.now()>deadline)throw Error('File search timeout')
      await wait(20)
    }
    const elapsed=await new Promise((resolve,reject)=>{
      const start=performance.now()
      const timeout=setTimeout(()=>{win.removeEventListener('sael:pane-rendered',on);reject(Error('File render timeout'))},60000)
      function on({detail}){
        if(detail.pane!=='spec'||detail.artifact!=='ART-SCALE-SHORT'||detail.windowMove)return
        clearTimeout(timeout);win.removeEventListener('sael:pane-rendered',on)
        resolve(performance.now()-start)
      }
      win.addEventListener('sael:pane-rendered',on);result.click()
    })
    rawMs.push(elapsed)
    status.textContent='ファイル表示計測 '+rawMs.length+' / 30'
  }
  const snapshot=await (await fetch('/api/status')).json()
  return {operation:'B03-like file open',snapshotId:snapshot.snapshotId,lines:10000,
    cacheMode:'fresh iframe application per sample; server and OS caches may be warm',
    viewport:[frame.clientWidth,frame.clientHeight],devicePixelRatio,userAgent:navigator.userAgent,
    summary:summarizeSamples(rawMs),rawMs}
}
async function run(){
  const started=performance.now()
  const loaded=new Promise(resolve=>frame.addEventListener('load',resolve,{once:true}))
  frame.src='/?metrics=1'
  await loaded
  const win=frame.contentWindow, doc=frame.contentDocument
  const deadline=Date.now()+180000
  while(!doc.querySelector('#spec .raw')||!doc.querySelector('#rtl .row')||!doc.querySelector('#jump option')){
    if(Date.now()>deadline)throw Error('Workbench readiness timeout')
    await wait(100)
  }
  const readyMs=performance.now()-started
  const select=doc.querySelector('#jump'), ids=[...select.options].map(o=>o.value).filter(id=>id.startsWith('REQ-SCALE-'))
  if(ids.length<2)throw Error('Scale requirements unavailable')
  const order=Array.from({length:30},(_,i)=>ids[i%ids.length])
  const firstPass={selectionToSpec:[],explicitLinkToRtl:[],total:[]}
  const repeatPass={selectionToSpec:[],explicitLinkToRtl:[],total:[]}
  const phases={first:{},repeat:{}}
  let samplePhase=null, requests=0, routes={}
  const originalFetch=win.fetch
  win.fetch=(...args)=>{
    requests++
    const url=new URL(typeof args[0]==='string'?args[0]:args[0].url,win.location.href)
    const route=url.pathname.startsWith('/api/lines/')?'lines':
      url.pathname.includes('/source-map')?'source-map':
      url.pathname.includes('/impact-ranges/')?'impact-ranges':
      url.pathname.includes('/markdown-context')?'markdown-context':
      url.pathname.includes('/window/')?'window':'other'
    routes[route]=(routes[route]||0)+1
    return originalFetch.apply(win,args)
  }
  win.addEventListener('sael:render-phase',({detail})=>{
    if(samplePhase)samplePhase[detail.phase]=(samplePhase[detail.phase]||0)+detail.ms
  })
  for(let i=0;i<63;i++){
    const id=order[i<3?i:(i-3)%30]
    samplePhase={};requests=0;routes={}
    const sample=await new Promise((resolve,reject)=>{
      const start=performance.now();let specMs,clickStart
      const timeout=setTimeout(()=>{win.removeEventListener('sael:pane-rendered',on);reject(Error('Selection timeout '+id))},60000)
      function on({detail}){
        if(detail.requirementId!==id||detail.windowMove)return
        if(detail.pane==='spec'&&clickStart===undefined){
          const links=doc.querySelector('#links'), link=links?.dataset.owner===id?links.querySelector('button[data-id]'):null
          if(!link){clearTimeout(timeout);win.removeEventListener('sael:pane-rendered',on);reject(Error('Missing link '+id));return}
          samplePhase.fetchCount=requests
          for(const [route,count] of Object.entries(routes))samplePhase['requests:'+route]=count
          if(i>=3){
            const group=i<33?phases.first:phases.repeat
            for(const [key,value] of Object.entries(samplePhase))(group[key]||=[]).push(value)
          }
          samplePhase=null
          specMs=performance.now()-start;clickStart=performance.now();link.click()
        }else if(detail.pane==='rtl'&&clickStart!==undefined){
          const end=performance.now();clearTimeout(timeout);win.removeEventListener('sael:pane-rendered',on)
          resolve([specMs,end-clickStart,end-start])
        }
      }
      win.addEventListener('sael:pane-rendered',on)
      select.value=id;select.dispatchEvent(new win.Event('change',{bubbles:true}))
    })
    if(i>=3){
      const pass=i<33?firstPass:repeatPass
      pass.selectionToSpec.push(sample[0]);pass.explicitLinkToRtl.push(sample[1]);pass.total.push(sample[2])
    }
  }
  const status=await (await fetch('/api/status')).json()
  const summarize=pass=>Object.fromEntries(Object.entries(pass).map(([key,values])=>[key,summarizeSamples(values)]))
  const summarizePhases=group=>Object.fromEntries(Object.entries(group).map(([key,values])=>{
    const summary=summarizeSamples(values)
    return [key,key==='fetchCount'||key.startsWith('requests:')?{samples:summary.samples,p50:summary.p50Ms,p95:summary.p95Ms,max:summary.maxMs}:summary]
  }))
  return {snapshotScope:'generated scale fixture; iframe, local HTTP, explicit link',snapshotId:status.snapshotId,
    viewport:[frame.clientWidth,frame.clientHeight],devicePixelRatio:win.devicePixelRatio,
    userAgent:navigator.userAgent,warmupSamples:3,cacheMode:'first and repeated selection in same session; cache residency not guaranteed',
    readyMs,firstPass:summarize(firstPass),repeatPass:summarize(repeatPass),
    phases:{first:summarizePhases(phases.first),repeat:summarizePhases(phases.repeat)},rawMs:{firstPass,repeatPass}}
}
try{
  const result=await (location.pathname==='/startup-benchmark'?startupBenchmark():
    location.pathname==='/open-benchmark'?openBenchmark():run())
  document.querySelector('#result').textContent=JSON.stringify(result,null,2)
  status.textContent='計測完了'
  await fetch('/benchmark-result',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(result)})
}catch(error){
  status.textContent=String(error)
  await fetch('/benchmark-result',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({error:String(error),viewport:[frame.clientWidth,frame.clientHeight]})})
}
