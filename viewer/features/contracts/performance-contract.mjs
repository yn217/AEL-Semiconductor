// Draws the Core-built performance view (docs/48 9.4); pass/fail and causality are decided by Core, never here.
import {evaluationWindowSpec,windowStatusLabel} from './evaluation-window.mjs'
export function budgetLabel(row){
  return row.status==='unknown'?'unknown ('+row.reason+(row.detail?': '+row.detail:'')+')':row.status
}
export function histogramBars(dist){
  if(!dist||dist.status!=='ok')return []
  const max=Math.max(...dist.counts,1)
  return dist.counts.map((count,index)=>({index,count,ratio:count/max}))
}
export function stallLabel(group){
  return group.causality==='evidenced'?'candidate (evidence: '+group.evidenceRefs.join(',')+')':'candidate (causality unknown)'
}

export function setupPerformanceContract(button,{request,snapshot,profileId,jump}){
  const dialog=document.createElement('dialog')
  dialog.id='performance-contract-view';dialog.className='decision-preview';dialog.setAttribute('aria-label','性能契約')
  dialog.innerHTML='<header><strong>性能契約 (候補)</strong><button data-close>閉じる</button></header>'+
    '<label>対象profile <input data-pf-target-profile></label> <label>対象版 <input data-pf-target-snapshot></label> <button data-pf-load>読込</button>'+
    '<p role="status" data-pf-status></p><div data-pf-budgets></div><div data-pf-distribution></div><div data-pf-timeline></div><div data-pf-stalls></div>'+
    '<p data-pf-selected></p>'
  document.body.append(dialog)
  const q=s=>dialog.querySelector(s)
  const status=q('[data-pf-status]')
  const log=[];dialog.dataset.pfLog='[]'
  const record=e=>{log.push(e);dialog.dataset.pfLog=JSON.stringify(log)}
  const select=(kind,id,anchors=[])=>{
    dialog.dataset.pfSelected=kind+':'+id
    const selected=q('[data-pf-selected]')
    selected.replaceChildren(document.createTextNode(kind+':'+id))
    for(const anchor of anchors){
      const link=document.createElement('button')
      link.textContent='根拠 '+anchor;link.dataset.pfAnchor=anchor
      link.onclick=()=>{dialog.close();jump?.(anchor)}
      selected.append(link)
    }
    record({select:kind,id})
  }
  const item=(parent,attrs,text,id,kind,anchors=[])=>{
    const b=document.createElement('button')
    for(const [k,v] of Object.entries(attrs))b.dataset[k]=v
    b.textContent=text
    b.addEventListener('click',()=>select(kind,id,anchors))
    parent.append(b)
  }
  function draw(view){
    for(const s of ['[data-pf-budgets]','[data-pf-distribution]','[data-pf-timeline]','[data-pf-stalls]'])q(s).replaceChildren()
    for(const row of view.budgets){
      const id=row.measurementId?row.budgetId+'/'+row.measurementId:row.budgetId
      item(q('[data-pf-budgets]'),{pfBudget:row.budgetId,pfBudgetState:row.status,pfReason:row.reason||''},
        `${row.budgetId} ${budgetLabel(row)}`+(row.status==='pass'||row.status==='fail'?` value ${row.value} limit ${row.limit} margin ${row.margin} source ${row.source} env ${row.environment}`:''),id,'budget',row.anchorRefs)
    }
    const dist=view.distribution,box=q('[data-pf-distribution]')
    box.dataset.pfDistribution=dist.status
    if(dist.status==='ok'){
      box.textContent=`n=${dist.sampleCount} min ${dist.min} max ${dist.max} bin ${dist.binWidth}`
      for(const bar of histogramBars(dist)){
        const d=document.createElement('div')
        d.dataset.pfBin=bar.index;d.dataset.pfCount=bar.count
        d.style.cssText='height:8px;background:currentColor;width:'+Math.round(bar.ratio*200)+'px;margin:1px'
        box.append(d)
      }
    }else box.textContent='unknown ('+dist.reason+')'
    for(const t of view.timeline.items){
      item(q('[data-pf-timeline]'),{pfTxn:t.id,pfTxnState:t.status},
        `${t.id} ${t.requestNs}→${t.responseNs===null?'?':t.responseNs} latency ${t.latencyNs===null?'unknown':t.latencyNs}`,t.id,'transaction',t.anchorRefs)
    }
    for(const u of view.timeline.unknown){
      const p=document.createElement('p');p.dataset.pfTxnUnknown=u.id;p.textContent=`${u.id} unknown (${u.reason})`
      q('[data-pf-timeline]').append(p)
    }
    for(const g of view.stallCandidates){
      item(q('[data-pf-stalls]'),{pfStall:g.resource,pfCausality:g.causality},
        `${g.resource} x${g.stallCount} ${stallLabel(g)}`,g.resource,'stall')
    }
  }
  let active=null
  async function load(){
    active?.abort()
    const controller=active=new AbortController()
    for(const s of ['[data-pf-budgets]','[data-pf-distribution]','[data-pf-timeline]','[data-pf-stalls]'])q(s).replaceChildren()
    const query=new URLSearchParams({snapshot:snapshot.snapshotId,profile:profileId})
    const tp=q('[data-pf-target-profile]').value.trim(),ts=q('[data-pf-target-snapshot]').value.trim()
    if(tp)query.set('targetProfile',tp)
    if(ts)query.set('targetSnapshot',ts)
    const inputs=Object.fromEntries([...dialog.querySelectorAll('[data-ew]')].map(el=>[el.dataset.ew,el.value]))
    query.set('evaluationWindow',JSON.stringify(evaluationWindowSpec(inputs)))
    status.textContent='取得中…'
    try{
      const response=await request('/api/v1/performance-contract?'+query,{signal:controller.signal,
        headers:{'X-SAEL-Session':snapshot.session||''}})
      if(!response.ok)throw new Error(response.status===409?'スナップショットを再読込してください':'取得できません')
      const payload=await response.json()
      if(active!==controller)return
      if(payload.snapshotId!==snapshot.snapshotId||payload.profileId!==profileId)throw new Error('版またはprofileが一致しません')
      const view=payload.data
      status.dataset.pfStatus=view.status
      q('[data-pf-window]').textContent=windowStatusLabel(view.evaluationWindow)
      if(view.status!=='ok'){status.textContent=`${view.status}: ${view.reason||''}`;record({load:view.status});return}
      status.textContent=`完了 (${view.provenance||'unspecified'})`
      draw(view)
      record({load:'ok',budgets:view.budgets.length})
    }catch(error){
      if(error.name==='AbortError'||active!==controller)return
      status.textContent=error.message;record({error:error.message})
    }
  }
  q('[data-pf-load]').addEventListener('click',load)
  q('[data-close]').addEventListener('click',()=>dialog.close())
  button.addEventListener('click',()=>dialog.showModal?.())
  return {load}
}
