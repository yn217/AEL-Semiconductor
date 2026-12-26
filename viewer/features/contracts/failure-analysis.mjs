// FAIL analysis display (docs/62 9.3). Core (failure_analysis.build_view) decides every state; this module only
// draws the three columns and never recomputes confirmation, order or unknown. Missing values show as 'unknown'.
export const UNKNOWN='unknown'
const text=v=>v===undefined||v===null||v===''?UNKNOWN:String(v)

export function buildColumns(data){
  const first=data?.firstObservedMismatch||{state:UNKNOWN}
  return {
    first:{state:first.state||UNKNOWN,eventTime:first.eventTime,refs:first.mismatchRefs||[],reason:first.reason},
    failures:data?.reportedFailures||[],
    candidates:data?.causalCandidates||[],
    prior:data?.priorRunFailures||[],
    ranges:data?.waveRanges||[],
    excluded:data?.excluded||[]
  }
}

export function setupFailureAnalysis(button,{request,snapshot,profileId}){
  const dialog=document.createElement('dialog')
  dialog.id='failure-analysis-view';dialog.className='decision-preview';dialog.setAttribute('aria-label','FAIL原因解析')
  dialog.innerHTML='<header><strong>FAIL原因解析 (手動登録の閲覧)</strong><button data-close>閉じる</button></header>'+
    '<label>対象profile <input data-fa-target-profile></label> <label>対象版 <input data-fa-target-snapshot></label> <button data-fa-load>読込</button>'+
    '<p role="status" data-fa-status></p>'+
    '<div style="display:flex;gap:1em"><section data-fa-col="first"><h4>最初の観測不一致</h4></section>'+
    '<section data-fa-col="reported"><h4>報告されたFAIL</h4></section>'+
    '<section data-fa-col="candidates"><h4>原因候補</h4></section></div>'+
    '<div data-fa-prior></div><div data-fa-ranges></div><div data-fa-excluded></div><p data-fa-selected></p>'+
    '<section aria-label="選択対象の根拠"><h4>選択対象の詳細</h4><pre data-fa-detail style="white-space:pre-wrap"></pre></section>'
  document.body.append(dialog)
  const q=s=>dialog.querySelector(s)
  const status=q('[data-fa-status]')
  const log=[];dialog.dataset.faLog='[]'
  const record=e=>{log.push(e);dialog.dataset.faLog=JSON.stringify(log)}
  const clear=()=>{
    for(const s of ['first','reported','candidates'])q(`[data-fa-col="${s}"]`).querySelectorAll('p,button').forEach(n=>n.remove())
    for(const s of ['[data-fa-prior]','[data-fa-ranges]','[data-fa-excluded]'])q(s).replaceChildren()
    q('[data-fa-selected]').textContent='';q('[data-fa-detail]').textContent=''
  }
  const add=(parent,tag,label,data,select,detail)=>{
    const el=document.createElement(tag);el.textContent=label
    for(const [k,v] of Object.entries(data))el.dataset[k]=v
    if(select)el.addEventListener('click',()=>{
      dialog.dataset.faSelected=select;q('[data-fa-selected]').textContent=select
      q('[data-fa-detail]').textContent=JSON.stringify((typeof detail==='function'?detail():detail)??{},null,2)
      record({select})
    })
    parent.append(el);return el
  }
  function draw(data){
    clear()
    const cols=buildColumns(data)
    const first=q('[data-fa-col="first"]')
    add(first,'p',`${cols.first.state}${cols.first.eventTime!==undefined?' t='+cols.first.eventTime:''} ${cols.first.refs.join(',')} ${cols.first.reason||''}`.trim(),
      {faFirst:cols.first.state,faFirstTime:text(cols.first.eventTime)})
    for(const f of cols.failures)add(q('[data-fa-col="reported"]'),'button',`${f.checkpointRef} t=${text(f.eventTime)} expected ${text(f.expected)} actual ${text(f.actual)}`,
      {faFailure:f.checkpointRef,faRun:f.runId},'failure:'+f.checkpointRef,
      ()=>({runId:f.runId,checkpoint:f.checkpointRef,instance:f.instanceRef??'unknown',time:f.eventTime??'unknown',
        expected:f.expected,actual:f.actual,classification:f.classification,logs:f.logAnchorRefs,waves:f.waveRefs,
        suggestedWindows:cols.ranges.filter(r=>r.runId===f.runId&&Number.isSafeInteger(f.eventTime)&&
          r.start<=f.eventTime&&f.eventTime<=r.end)}))
    for(const c of cols.candidates)add(q('[data-fa-col="candidates"]'),'button',`${c.id||c.hypothesis} ${c.displayLabel} (${c.displayState})`,
      {faCandidate:c.id||c.hypothesis,faState:c.displayState},'candidate:'+(c.id||c.hypothesis),c)
    for(const f of cols.prior)add(q('[data-fa-prior]'),'p',`履歴 ${f.runId} ${f.checkpointRef} expected ${text(f.expected)} actual ${text(f.actual)}`,
      {faPrior:f.runId+':'+f.checkpointRef})
    for(const r of cols.ranges)add(q('[data-fa-ranges]'),'p',`波形範囲 ${r.runId} ${r.start}-${r.end}`,{faRange:`${r.start}-${r.end}`})
    cols.excluded.forEach((e,i)=>add(q('[data-fa-excluded]'),'p',`除外 ${e.id||e.checkpointRef||i}`,{faExcluded:e.id||e.checkpointRef||String(i)}))
  }
  async function load(){
    clear()
    const query=new URLSearchParams({snapshot:snapshot.snapshotId,profile:profileId})
    const tp=q('[data-fa-target-profile]').value.trim(),ts=q('[data-fa-target-snapshot]').value.trim()
    if(tp)query.set('targetProfile',tp)
    if(ts)query.set('targetSnapshot',ts)
    status.textContent='取得中…'
    try{
      const response=await request('/api/v1/failure-analysis?'+query)
      if(!response.ok)throw new Error(response.status===409?'スナップショットを再読込してください':'取得できません')
      const payload=await response.json()
      if(payload.snapshotId!==snapshot.snapshotId||payload.profileId!==profileId)throw new Error('版またはprofileが一致しません')
      const data=payload.data
      status.dataset.faStatus=data.status
      if(data.status!=='ok'){status.textContent=`${data.status}: ${data.reason||''}`;record({load:data.status});return}
      status.textContent=`完了 (${data.provenance||'unspecified'})`
      draw(data)
      record({load:'ok',failures:data.reportedFailures.length})
    }catch(error){
      status.textContent=error.message;record({error:error.message})
    }
  }
  q('[data-fa-load]').addEventListener('click',load)
  q('[data-close]').addEventListener('click',()=>dialog.close())
  button.addEventListener('click',()=>dialog.showModal?.())
  return {load}
}
