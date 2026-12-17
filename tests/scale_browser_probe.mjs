import {summarizeSamples} from '/render-metrics.mjs'

const frame=document.querySelector('iframe'), status=document.querySelector('#status')
const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms))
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
  for(let i=0;i<63;i++){
    const id=order[i<3?i:(i-3)%30]
    const sample=await new Promise((resolve,reject)=>{
      const start=performance.now();let specMs,clickStart
      const timeout=setTimeout(()=>{win.removeEventListener('sael:pane-rendered',on);reject(Error('Selection timeout '+id))},60000)
      function on({detail}){
        if(detail.requirementId!==id||detail.windowMove)return
        if(detail.pane==='spec'&&clickStart===undefined){
          const links=doc.querySelector('#links'), link=links?.dataset.owner===id?links.querySelector('button[data-id]'):null
          if(!link){clearTimeout(timeout);win.removeEventListener('sael:pane-rendered',on);reject(Error('Missing link '+id));return}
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
  return {snapshotScope:'generated scale fixture; iframe, local HTTP, explicit link',snapshotId:status.snapshotId,
    viewport:[frame.clientWidth,frame.clientHeight],devicePixelRatio:win.devicePixelRatio,
    userAgent:navigator.userAgent,warmupSamples:3,cacheMode:'first and repeated selection in same session; cache residency not guaranteed',
    readyMs,firstPass:summarize(firstPass),repeatPass:summarize(repeatPass),rawMs:{firstPass,repeatPass}}
}
try{
  const result=await run()
  document.querySelector('#result').textContent=JSON.stringify(result,null,2)
  status.textContent='計測完了'
  await fetch('/benchmark-result',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(result)})
}catch(error){
  status.textContent=String(error)
  await fetch('/benchmark-result',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({error:String(error),viewport:[frame.clientWidth,frame.clientHeight]})})
}
