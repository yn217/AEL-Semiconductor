// Fixed-size storage keeps long interactive sessions bounded.
export function createTrialBuffer(capacity=10000){
  if(!Number.isSafeInteger(capacity)||capacity<1)throw RangeError('positive capacity required')
  const items=[]
  let next=0,dropped=0
  return {
    push(value){
      if(items.length<capacity)items.push(value)
      else {items[next]=value;next=(next+1)%capacity;dropped++}
    },
    values(){return dropped?items.slice(next).concat(items.slice(0,next)):items.slice()},
    get dropped(){return dropped},
    clear(){items.length=0;next=0;dropped=0}
  }
}

export function summarizeSamples(values) {
  if(!values.length)return null
  const sorted=values.slice().sort((a,b)=>a-b)
  const percentile=p=>sorted[Math.ceil(sorted.length*p)-1]
  return {samples:sorted.length,p50Ms:percentile(.5),p95Ms:percentile(.95),p99Ms:percentile(.99),p99SampleSufficient:sorted.length>=100,maxMs:sorted.at(-1)}
}

// Store durations only. Long-task attribution can include private URLs.
export function createLongTaskTracker(Observer=globalThis.PerformanceObserver,capacity=1000){
  const samples=createTrialBuffer(capacity)
  let observer=null,count=0,totalMs=0
  if(Observer?.supportedEntryTypes?.includes('longtask')){
    try{
      observer=new Observer(list=>{
        for(const entry of list.getEntries())if(Number.isFinite(entry.duration)&&entry.duration>=0){
          samples.push(entry.duration);count++;totalMs+=entry.duration
        }
      })
      observer.observe({type:'longtask'})
    }catch{observer?.disconnect();observer=null}
  }
  return {
    report:()=>({supported:!!observer,count,totalMs,dropped:samples.dropped,distribution:summarizeSamples(samples.values())}),
    reset(){samples.clear();count=0;totalMs=0},
    stop(){observer?.disconnect()}
  }
}

// A preview alone is insufficient: both panes must have rendered for the
// same hydrated requirement before reporting interactive startup.
export function createInitialPaneReadiness(){
  let ready=false
  const panes=new Map()
  return ({pane,requirementId,hydrated,windowMove,painted})=>{
    if(ready||windowMove||!['spec','rtl'].includes(pane))return false
    if(!hydrated||!requirementId||(pane==='rtl'&&!painted)){
      panes.delete(pane)
      return false
    }
    panes.set(pane,requirementId)
    if(panes.has('spec')&&panes.get('spec')===panes.get('rtl')){ready=true;return true}
    return false
  }
}

// Opt-in measurements use the same paint notifications as the comparison view.
export function setupRenderMetrics(snapshot,{initialStartup=true,onStop=()=>{},startupTimeoutMs=120000}={}) {
  const lifetime=new AbortController(), listenerOptions={signal:lifetime.signal}
  const longTasks=createLongTaskTracker()
  const samples={selectionToHighlight:[],selectionToSpec:[],selectionToRtl:[],explicitLinkToRtl:[]}
  const trialBuffer=createTrialBuffer(), operations={}, opens=new Map()
  let cacheMode='unknown'
  const record=(operationId,state,elapsedMs,correct,mode=cacheMode,details={})=>{
    trialBuffer.push({operationId,state:state==='completed'?'success':state==='timeout'?'timeout':'interrupted',
      outcome:state,elapsedMs,correct,cacheMode:mode,snapshotId:snapshot.snapshotId,profileId:snapshot.profileId,...details})
  }
  const first={}, phases={}, limit=1000, initialReady=createInitialPaneReadiness()
  const outcomes={selection:{completed:0,timeout:0,superseded:0,stopped:0},
    link:{completed:0,timeout:0,superseded:0,stopped:0}}
  let interactiveMs=null
  let selection=null, link=null, highlight=null
  let userEvent=null
  const now=()=>performance.now()
  let startupFinished=!initialStartup
  const startupTimer=initialStartup?setTimeout(()=>{
    if(startupFinished)return
    startupFinished=true
    record('initial_display','timeout',now(),false)
  },Math.max(0,startupTimeoutMs-now())):null
  for(const type of ['click','change','keydown'])document.addEventListener(type,()=>{
    const event={start:now()};userEvent=event
    setTimeout(()=>{if(userEvent===event)userEvent=null},0)
  },{capture:true,signal:lifetime.signal})
  function interactiveControlsReady(){
    const jump=document.querySelector('#jump'), nav=document.querySelector('#relation-bar')
    return !!(jump&&!jump.disabled&&jump.options?.length&&nav&&!nav.hidden)
  }
  function markInteractive(){
    if(lifetime.signal.aborted||startupFinished)return
    if(!interactiveControlsReady()){
      requestAnimationFrame(markInteractive)
      return
    }
    startupFinished=true
    clearTimeout(startupTimer)
    interactiveMs=now()
    record('initial_display','completed',interactiveMs,true)
    performance.mark('sael-interactive-ready')
  }
  const append=(key,value)=>{samples[key].push(value);if(samples[key].length>limit)samples[key].shift()}
  window.addEventListener('sael:open-start',({detail})=>{
    opens.set(detail.side+':'+detail.token,cacheMode)
    if(opens.size>100)opens.delete(opens.keys().next().value)
  },listenerOptions)
  window.addEventListener('sael:open-measured',({detail})=>{
    const key=detail.side+':'+detail.token
    if(!opens.has(key))return
    const mode=opens.get(key);opens.delete(key)
    record(detail.lineCount===10000?'open_10k_file':'open_file',detail.outcome,
      detail.elapsedMs,detail.outcome==='completed',mode,{lineCount:detail.lineCount})
  },listenerOptions)
  function finish(kind,result){
    const pending=kind==='selection'?selection:link
    if(!pending)return
    clearTimeout(pending.timer);outcomes[kind][result]++
    record(kind==='selection'?'select_counterpart':'explicit_link',result,
      now()-pending.start,result==='completed',pending.mode)
    if(kind==='selection')selection=null
    else link=null
  }
  function pending(kind,id){
    finish(kind,'superseded')
    const item={id,mode:cacheMode,start:now(),timer:setTimeout(()=>finish(kind,'timeout'),15000)}
    if(kind==='selection')selection=item
    else link=item
  }
  function finishHighlight(outcome){
    if(!highlight)return
    clearTimeout(highlight.timer)
    if(outcome==='completed'&&highlight.userEvent)append('selectionToHighlight',now()-highlight.start)
    record('selection_highlight',outcome,now()-highlight.start,outcome==='completed'&&highlight.userEvent,highlight.mode)
    highlight=null
  }
  window.addEventListener('sael:selection-start',event=>{
    finishHighlight('superseded')
    highlight={...event.detail,start:userEvent?.start??now(),userEvent:!!userEvent,mode:cacheMode,timer:setTimeout(()=>finishHighlight('timeout'),15000)}
    pending('selection',event.detail.id)
    finish('link','superseded')
  },listenerOptions)
  window.addEventListener('sael:selection-painted',event=>{
    if(highlight&&highlight.id===event.detail.id&&highlight.epoch===event.detail.epoch)finishHighlight('completed')
  },listenerOptions)
  window.addEventListener('sael:operation-timing',({detail:{operation,phase,outcome,ms}})=>{
    if(!Number.isFinite(ms)||ms<0||!['verification-save','source-range','source-prefetch'].includes(operation))return
    const key=[operation,phase,outcome,cacheMode].join('/')
    if(operation==='source-range'||operation==='source-prefetch')
      record(operation.replaceAll('-','_'),outcome,ms,outcome==='completed',cacheMode)
    const values=operations[key]??=[]
    values.push(ms);if(values.length>limit)values.shift()
  },listenerOptions)
  window.addEventListener('sael:render-phase',({detail:{phase,ms}})=>{
    const values=phases[phase]??=[]
    values.push(ms)
    if(values.length>limit)values.shift()
  },listenerOptions)
  document.addEventListener('click',event=>{
    // A manual candidate preview starts a separate interaction. Do not charge
    // the time spent waiting for that click to the preceding selection.
    if(event.target.closest?.('#candidate-preview'))finish('selection','superseded')
    if(event.target.closest?.('#links button[data-id]')){
      finish('selection','superseded')
      pending('link',document.querySelector('#jump').value)
    }
  },{capture:true,signal:lifetime.signal})
  window.addEventListener('sael:pane-rendered',event=>{
    const {pane,requirementId,windowMove,painted,hydrated}=event.detail
    if(initialStartup&&initialReady(event.detail)){
      markInteractive()
    }
    if(windowMove)return
    if(initialStartup&&first[pane]===undefined)first[pane]=now()
    if(pane==='spec'&&selection?.id===requirementId&&!selection.specSeen){
      append('selectionToSpec',now()-selection.start)
      selection.specSeen=true
    }
    if(pane==='rtl'&&painted&&hydrated&&selection?.id===requirementId){
      append('selectionToRtl',now()-selection.start)
      finish('selection','completed')
    }
    if(pane==='rtl'&&painted&&hydrated&&link?.id===requirementId){
      append('explicitLinkToRtl',now()-link.start)
      finish('link','completed')
    }
  },listenerOptions)
  const button=document.createElement('button')
  button.textContent='描画計測'
  document.querySelector('footer').append(button)
  const dialog=document.createElement('dialog')
  dialog.setAttribute('aria-label','描画計測結果')
  dialog.innerHTML='<header><strong>描画計測結果</strong><button data-close>閉じる</button></header>'+
    '<p>要求選択と関連リンクの操作を計測します。描画後の2フレームを含みます。</p>'+
    '<label>キャッシュ条件 <select data-mode><option value="unknown">未記録</option><option value="cold">cold</option><option value="warm">warm</option></select></label> '+
    '<label>Fixture digest <input data-fixture></label> <label>Build digest <input data-build></label>'+
    '<pre role="status"></pre><button data-refresh>更新</button><button data-export>JSON出力</button><button data-reset>計測をリセット</button>'+
    '<button data-stop>計測を終了</button>'
  document.body.append(dialog)
  dialog.querySelector('[data-mode]').onchange=e=>{cacheMode=e.target.value}
  function reportData(){
    const trials=trialBuffer.values()
    const mode=dialog.querySelector('[data-mode]').value
    return {snapshotId:snapshot.snapshotId,profileId:snapshot.profileId,
      fixtureDigest:dialog.querySelector('[data-fixture]').value||null,
      buildDigest:dialog.querySelector('[data-build]').value||null,cacheMode:mode,
      environment:{userAgent:navigator.userAgent,logicalCores:navigator.hardwareConcurrency||null,
        viewport:[innerWidth,innerHeight],devicePixelRatio},
      rawTrials:trials.map(t=>({...t})),droppedTrialCount:trialBuffer.dropped,longTasks:longTasks.report(),
      mode:initialStartup?'navigation':'enabled during session',
      viewport:[innerWidth,innerHeight],devicePixelRatio,
      firstPaneMs:first,interactiveMs,selectionToHighlight:summarizeSamples(samples.selectionToHighlight),selectionToSpec:summarizeSamples(samples.selectionToSpec),
      selectionToRtl:summarizeSamples(samples.selectionToRtl),
      explicitLinkToRtl:summarizeSamples(samples.explicitLinkToRtl),
      byCacheMode:Object.fromEntries(['unknown','cold','warm'].map(mode=>[mode,
        Object.fromEntries(['selection_highlight','select_counterpart','explicit_link','open_file','open_10k_file','source_range','source_prefetch'].map(operation=>
          [operation,summarizeSamples(trials.filter(t=>t.cacheMode===mode&&t.operationId===operation&&t.state==='success').map(t=>t.elapsedMs))]))])),
      operationTimings:Object.fromEntries(Object.entries(operations).map(([key,values])=>[key,summarizeSamples(values)])),
      outcomes,
      phases:Object.fromEntries(Object.entries(phases).map(([key,values])=>[key,summarizeSamples(values)])),
      scope:'Browser navigation start to first pane, and user actions to two animation frames'}
  }
  function refresh(){
    dialog.querySelector('pre').textContent=JSON.stringify(reportData(),null,2)
  }
  button.onclick=()=>{refresh();dialog.showModal()}
  dialog.querySelector('[data-close]').onclick=()=>dialog.close()
  dialog.querySelector('[data-refresh]').onclick=refresh
  dialog.querySelector('[data-export]').onclick=()=>{
    const url=URL.createObjectURL(new Blob([JSON.stringify(reportData(),null,2)],{type:'application/json'}))
    const link=document.createElement('a');link.href=url;link.download='sael-render-measurements.json';link.click()
    setTimeout(()=>URL.revokeObjectURL(url),1000)
  }
  dialog.querySelector('[data-reset]').onclick=()=>{
    window.dispatchEvent(new Event('sael:metrics-stopped'))
    finishHighlight('superseded');finish('selection','superseded');finish('link','superseded')
    for(const counts of Object.values(outcomes))for(const key of Object.keys(counts))counts[key]=0
    for(const values of [...Object.values(samples),...Object.values(phases),...Object.values(operations)])values.length=0
    trialBuffer.clear()
    longTasks.reset()
    refresh()
  }
  function stop(){
    if(lifetime.signal.aborted)return
    clearTimeout(startupTimer)
    window.dispatchEvent(new Event('sael:metrics-stopped'))
    finishHighlight('stopped');finish('selection','stopped');finish('link','stopped')
    lifetime.abort()
    longTasks.stop()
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
