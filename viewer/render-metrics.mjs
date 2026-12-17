export function summarizeSamples(values) {
  if(!values.length)return null
  const sorted=values.slice().sort((a,b)=>a-b)
  const percentile=p=>sorted[Math.ceil(sorted.length*p)-1]
  return {samples:sorted.length,p50Ms:percentile(.5),p95Ms:percentile(.95),maxMs:sorted.at(-1)}
}

// A preview alone is insufficient: both panes must have rendered for the
// same hydrated requirement before reporting interactive startup.
export function createInitialPaneReadiness(){
  let owner=null, ready=false
  const panes=new Set()
  return ({pane,requirementId,hydrated,windowMove})=>{
    if(ready||!hydrated||windowMove||!['spec','rtl'].includes(pane))return false
    if(owner===null)owner=requirementId
    if(requirementId!==owner)return false
    panes.add(pane)
    if(panes.size===2){ready=true;return true}
    return false
  }
}

// Opt-in measurements use the same paint notifications as the comparison view.
export function setupRenderMetrics(snapshot,{initialStartup=true,onStop=()=>{}}={}) {
  const lifetime=new AbortController(), listenerOptions={signal:lifetime.signal}
  const samples={selectionToSpec:[],selectionToRtl:[],explicitLinkToRtl:[]}
  const first={}, phases={}, limit=1000, initialReady=createInitialPaneReadiness()
  let interactiveMs=null
  let selection=null, link=null
  const now=()=>performance.now()
  const append=(key,value)=>{samples[key].push(value);if(samples[key].length>limit)samples[key].shift()}
  window.addEventListener('sael:selection-start',event=>{
    selection={id:event.detail.id,start:now()}
    link=null
  },listenerOptions)
  window.addEventListener('sael:render-phase',({detail:{phase,ms}})=>{
    const values=phases[phase]??=[]
    values.push(ms)
    if(values.length>limit)values.shift()
  },listenerOptions)
  document.addEventListener('click',event=>{
    if(event.target.closest('#links button[data-id]'))link={start:now(),id:document.querySelector('#jump').value}
  },{capture:true,signal:lifetime.signal})
  window.addEventListener('sael:pane-rendered',event=>{
    const {pane,requirementId,windowMove,linked}=event.detail
    if(initialStartup&&initialReady(event.detail)){
      interactiveMs=now()
      performance.mark('sael-interactive-ready')
    }
    if(windowMove)return
    if(initialStartup&&first[pane]===undefined)first[pane]=now()
    if(pane==='spec'&&selection?.id===requirementId&&!selection.specSeen){
      append('selectionToSpec',now()-selection.start)
      selection.specSeen=true
    }
    if(pane==='rtl'&&linked&&selection?.id===requirementId){
      if(!link)append('selectionToRtl',now()-selection.start)
      selection=null
    }
    if(pane==='rtl'&&linked&&link?.id===requirementId){
      append('explicitLinkToRtl',now()-link.start)
      link=null
    }
  },listenerOptions)
  const button=document.createElement('button')
  button.textContent='描画計測'
  document.querySelector('footer').append(button)
  const dialog=document.createElement('dialog')
  dialog.setAttribute('aria-label','描画計測結果')
  dialog.innerHTML='<header><strong>描画計測結果</strong><button data-close>閉じる</button></header>'+
    '<p>要求選択と関連リンクの操作を計測します。描画後の2フレームを含みます。</p>'+
    '<pre role="status"></pre><button data-refresh>更新</button><button data-reset>計測をリセット</button>'+
    '<button data-stop>計測を終了</button>'
  document.body.append(dialog)
  function refresh(){
    const report={snapshotId:snapshot.snapshotId,profileId:snapshot.profileId,
      mode:initialStartup?'navigation':'enabled during session',
      viewport:[innerWidth,innerHeight],devicePixelRatio,
      firstPaneMs:first,interactiveMs,selectionToSpec:summarizeSamples(samples.selectionToSpec),
      selectionToRtl:summarizeSamples(samples.selectionToRtl),
      explicitLinkToRtl:summarizeSamples(samples.explicitLinkToRtl),
      phases:Object.fromEntries(Object.entries(phases).map(([key,values])=>[key,summarizeSamples(values)])),
      scope:'Browser navigation start to first pane, and user actions to two animation frames'}
    dialog.querySelector('pre').textContent=JSON.stringify(report,null,2)
  }
  button.onclick=()=>{refresh();dialog.showModal()}
  dialog.querySelector('[data-close]').onclick=()=>dialog.close()
  dialog.querySelector('[data-refresh]').onclick=refresh
  dialog.querySelector('[data-reset]').onclick=()=>{
    for(const values of [...Object.values(samples),...Object.values(phases)])values.length=0
    refresh()
  }
  function stop(){
    if(lifetime.signal.aborted)return
    lifetime.abort()
    document.documentElement.removeAttribute('data-render-metrics')
    dialog.close()
    dialog.remove()
    button.remove()
    onStop()
  }
  dialog.querySelector('[data-stop]').onclick=stop
  document.documentElement.setAttribute('data-render-metrics','')
  return stop
}
