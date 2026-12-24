// View model for docs/60 §9.3: formal counterexample, assumptions, property and result side by side.
// Formal (solver) steps and simulated waveform samples are kept in separate lanes and never merged.
export function formalLane(result){
  const cx=result&&result.counterexample
  if(!cx)return {origin:'formal',available:false,steps:[],unknown:['counterexample']}
  return {origin:'formal',available:true,label:'formal counterexample (not simulation)',
    steps:cx.steps.map(s=>({step:s.step,domain:s.domain==null?'unknown':s.domain,
      signals:s.signals.map(g=>({symbol:g.symbol,value:g.value==null?'unknown':String(g.value)}))})),
    initialState:cx.initialState==null?'unknown':cx.initialState,
    assumptionRefs:cx.assumptionRefs||[],violatedProperty:cx.violatedProperty==null?'unknown':cx.violatedProperty,
    unknown:cx.unknown||[]}
}
export function simLane(samples){
  return {origin:'simulation',available:Array.isArray(samples)&&samples.length>0,samples:Array.isArray(samples)?samples:[]}
}
export function acceptFormalResponse(result,snapshot){
  if(!result||typeof result!=='object'||result.state!=='ready'||!['ok','unknown','rejected'].includes(result.status))return {ok:false,reason:'invalid'}
  if(result.snapshotId!==snapshot)return {ok:false,reason:'version-mismatch'}
  return {ok:true}
}
const add=(doc,parent,tag,text,data={})=>{
  const el=doc.createElement(tag);el.textContent=text;Object.assign(el.dataset,data);parent.append(el);return el
}
export function renderFormal(doc,report){
  const root=doc.createElement('section');root.className='formal-verification'
  for(const r of report.rejected||[])add(doc,root,'p',`未判定: 取り込み拒否 (${r.reason}${r.taskRef?' '+r.taskRef:''})`,{fvRejected:r.reason})
  for(const result of report.results||[]){
    const model=compareModel(result,null,[])
    const box=add(doc,root,'div','',{fvResult:String(result.taskRef),status:result.normalizedStatus,acceptance:result.acceptance})
    const left=add(doc,box,'div','',{fvSide:'left'})
    add(doc,left,'p',`原文: ${model.left.sourceText}`,{fvSource:''})
    add(doc,left,'p',`仮定: ${model.left.assumptions.join(', ')||'unknown'}`,{fvAssumptions:''})
    const right=add(doc,box,'div','',{fvSide:'right'})
    add(doc,right,'p',`property: ${model.right.propertyRef} / ${model.right.status} / ${model.right.acceptance}`,{fvProperty:''})
    const oos=add(doc,right,'ul','',{fvOutOfScope:''})
    for(const o of model.right.outOfScope)add(doc,oos,'li',`${o.kind}: ${o.ref}`,{kind:o.kind})
    const formal=model.lanes.formal,lane=add(doc,box,'div','',{fvLane:'formal',available:String(formal.available)})
    add(doc,lane,'strong',formal.label||'formal counterexample: unknown')
    for(const s of formal.steps)add(doc,lane,'div',`step ${s.step} [${s.domain}] `+s.signals.map(g=>`${g.symbol}=${g.value}`).join(', '),{step:String(s.step)})
    if(formal.available)add(doc,lane,'p',`initial: ${formal.initialState} / violated: ${formal.violatedProperty}`,{fvInitial:''})
    add(doc,box,'div',model.lanes.simulation.available?'simulation waveform':'simulation waveform: なし',{fvLane:'simulation',available:String(model.lanes.simulation.available)})
  }
  return root
}
export function setupFormalVerification(button,{request,snapshot,currentSnapshot=()=>snapshot.snapshotId}){
  const dialog=document.createElement('dialog')
  dialog.id='formal-verification-view';dialog.className='decision-preview';dialog.setAttribute('aria-label','Formal Verification')
  dialog.innerHTML='<header><strong>Formal Verification</strong><button data-fv-reload>再読込</button><button data-close>閉じる</button></header>'+
    '<p role="status" data-fv-status></p><div data-fv-body></div>'
  document.body.append(dialog)
  const status=dialog.querySelector('[data-fv-status]'),body=dialog.querySelector('[data-fv-body]')
  let active=null
  const load=async()=>{
    active?.abort()
    const controller=active=new AbortController(),asked=currentSnapshot()
    status.textContent='取得中…';dialog.dataset.fvStale='true'
    try{
      const response=await request(`/api/formal-verification/${asked}`,{signal:controller.signal})
      if(!response.ok)throw new Error(response.status===409?'スナップショットを再読込してください':'取得できません')
      const data=await response.json()
      if(controller.signal.aborted||asked!==currentSnapshot())return
      if(!acceptFormalResponse(data,asked).ok)throw new Error('版が一致しない応答を破棄しました')
      dialog.dataset.fvVersion=data.snapshotId;dialog.dataset.fvStale='false'
      body.replaceChildren()
      if(data.status!=='ok'||!data.report){status.textContent=`未判定: ${data.reason||''}`;return}
      status.textContent=`取得済み (profile ${data.profileId})`
      body.append(renderFormal(document,data.report))
    }catch(error){
      if(error.name!=='AbortError'){status.textContent=error.message;body.replaceChildren()}
    }
  }
  dialog.querySelector('[data-close]').onclick=()=>dialog.close()
  dialog.querySelector('[data-fv-reload]').onclick=load
  button.onclick=()=>{dialog.showModal();load()}
}
// Left: requirement text and assumptions. Right: property, result and what is not covered.
export function compareModel(result,sourceText,simSamples){
  return {
    left:{sourceText:sourceText==null?'unknown':sourceText,assumptions:(result.counterexample&&result.counterexample.assumptionRefs)||[]},
    right:{propertyRef:result.propertyRef==null?'unknown':result.propertyRef,status:result.normalizedStatus,
      acceptance:result.acceptance,outOfScope:result.outOfScope||[]},
    lanes:{formal:formalLane(result),simulation:simLane(simSamples)}}
}
