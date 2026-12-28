// Code coverage view model (docs/58 §9.4). Pure: no fetch, no inferred PASS, no cross-metric averages.
export const METRICS=['line','statement','branch','condition','toggle','fsm']
let coverageGutter=null
export function currentCoverageGutter(snapshot,profile){
  return coverageGutter?.snapshot===snapshot&&coverageGutter?.profile===profile?coverageGutter.gutter:{}
}
function publishCoverageGutter(snapshot,profile,gutter){
  coverageGutter={snapshot,profile,gutter}
  window.dispatchEvent(new CustomEvent('sael:coverage-gutter',{detail:{snapshot,profile,gutter}}))
}
const OUTCOME={branch:'branchOutcome',toggle:'toggleDirection',fsm:'fsmStateOrTransition'}

export function validSpan(span,lineCounts){
  if(!span||typeof span.artifactRef!=='string')return false
  const {startLine:s,endLine:e}=span, n=lineCounts?.[span.artifactRef]
  return Number.isSafeInteger(s)&&Number.isSafeInteger(e)&&s>=1&&e>=s&&Number.isSafeInteger(n)&&e<=n
}

// A region's jump target is its first span only when every span resolves; otherwise null (no jump, no highlight).
export function jumpTarget(region,lineCounts){
  const spans=region?.sourceSpans
  if(!Array.isArray(spans)||!spans.length||!spans.every(s=>validSpan(s,lineCounts)))return null
  return {artifactRef:spans[0].artifactRef,line:spans[0].startLine}
}

const hasToolAttributes=o=>!!o?.toolAttributes&&Object.keys(o.toolAttributes).length>0

function regionState(r,m,located,exclusions,waivers,snapshot,profile){
  if(hasToolAttributes(r)||hasToolAttributes(m))return 'unknown'
  if(!m||m.status==='unmeasured')return 'unmeasured'
  if(m.exclusionRef){
    const ex=exclusions.get(m.exclusionRef)
    const a=ex?.anchor
    const anchored=a&&a.artifactRef===r.artifactRef&&Array.isArray(r.sourceSpans)&&r.sourceSpans.length>0&&
      r.sourceSpans.every(s=>s.startLine>=a.startLine&&s.endLine<=a.endLine)
    return ex?.approval==='approved'&&ex.snapshotId===snapshot&&ex.profileId===profile&&
      anchored&&waivers.has(m.exclusionRef)&&!(m.hitCount>0)?'excluded':'unknown'
  }
  if(m.status!=='measured'||!Number.isSafeInteger(m.hitCount)||m.hitCount<0||!located)return 'unknown'
  return m.hitCount>0?'hit':'hit0'
}

const emptyCell=()=>({hit:0,hit0:0,unmeasured:0,excluded:0,unknown:0,total:0,percent:null})
function finish(c){
  const denom=c.hit+c.hit0
  c.total=denom+c.unmeasured+c.unknown+c.excluded
  // Percent only when nothing is unmeasured/unknown; otherwise it would present an unfounded confirmed value.
  c.percent=denom&&!c.unmeasured&&!c.unknown?Math.round(10000*c.hit/denom)/100:null
  return c
}

export function gutterState(states){
  if(states.includes('unknown'))return 'unknown'
  if(states.includes('hit0'))return 'miss'
  if(states.includes('unmeasured'))return 'unmeasured'
  return states.every(s=>s==='excluded')?'excluded':'hit'
}

export const GUTTER_MARK={hit:'✓ hit',miss:'✗ hit 0',unmeasured:'– 未計測',excluded:'⊘ 除外',unknown:'? 不明'}

export function buildCoverageView(report,{snapshot,profile,lineCounts={},waiverIds=[]}={}){
  const rejected=[], regions=new Map(), seen=new Map(), measures=new Map(), conflicts=new Set()
  const waivers=new Set(waiverIds)
  const context=report?.snapshot===snapshot&&report?.profile===profile
  const exclusions=new Map(context?(report.exclusions||[]).map(e=>[e.id,e]):[])
  if(!context)rejected.push({reason:'snapshot-or-profile-mismatch',snapshot:report?.snapshot,profile:report?.profile})
  for(const m of context?report.measurements||[]:[]){
    const key=report.runId+'\0'+m.regionRef
    if(seen.has(key)){
      rejected.push({reason:'duplicate-measurement',regionRef:m.regionRef})
      if(JSON.stringify(seen.get(key))!==JSON.stringify(m))conflicts.add(m.regionRef)
      continue
    }
    seen.set(key,m);measures.set(m.regionRef,m)
  }
  for(const r of context?report.regions||[]:[]){
    if(!METRICS.includes(r.metricKind)){rejected.push({reason:'unknown-metric',regionRef:r.id});continue}
    if(regions.has(r.id)){rejected.push({reason:'duplicate-region',regionRef:r.id});continue}
    regions.set(r.id,r)
  }
  const rows=new Map(), gutter={}, items=[], raw={}
  const cellOf=(path,metric)=>{
    if(!rows.has(path))rows.set(path,{path,depth:path.split('.').length-1,cells:Object.fromEntries(METRICS.map(k=>[k,emptyCell()]))})
    return rows.get(path).cells[metric]
  }
  for(const r of regions.values()){
    const target=jumpTarget(r,lineCounts), m=measures.get(r.id), conflict=conflicts.has(r.id)
    const state=conflict?'unknown':regionState(r,m,!!target,exclusions,waivers,snapshot,profile)
    const inst=typeof r.instanceRef==='string'&&r.instanceRef?r.instanceRef:null
    const parts=inst?inst.split('.'):['(instance unknown)']
    for(let i=1;i<=parts.length;i++)cellOf(parts.slice(0,i).join('.'),r.metricKind)[state]++
    items.push({id:r.id,metric:r.metricKind,instance:inst,state,detail:OUTCOME[r.metricKind]?r[OUTCOME[r.metricKind]]??null:null,
      exclusionRef:m?.exclusionRef??null,hitCount:conflict?null:m?.hitCount??null,jump:target})
    if(target)for(const span of r.sourceSpans){
      const lines=(raw[span.artifactRef]??={})
      for(let l=span.startLine;l<=span.endLine;l++)((lines[l]??={})[r.metricKind]??=[]).push(state)
    }
  }
  for(const row of rows.values())for(const k of METRICS)finish(row.cells[k])
  for(const [art,lines] of Object.entries(raw)){
    gutter[art]={}
    for(const [l,per] of Object.entries(lines))gutter[art][l]=Object.fromEntries(Object.entries(per).map(([k,s])=>[k,gutterState(s)]))
  }
  const breakdown={}
  for(const it of items)if(OUTCOME[it.metric]){
    const b=((breakdown[it.metric]??={})[it.detail??'unknown']??={hit:0,hit0:0,unmeasured:0,excluded:0,unknown:0})
    b[it.state]++
  }
  return {snapshot,profile,runId:report?.runId??null,rows:[...rows.values()].sort((a,b)=>a.path<b.path?-1:1),gutter,items,breakdown,rejected}
}

const UNDECIDED='未判定'
const STATE_LABEL={hit:'hit',hit0:'hit 0',unmeasured:'未計測',excluded:'除外',unknown:'不明'}
const add=(doc,parent,tag,text,data={})=>{
  const el=doc.createElement(tag);el.textContent=text;Object.assign(el.dataset,data);parent.append(el);return el
}

export function acceptCodeCoverageResponse(result,snapshot){
  if(!result||typeof result!=='object'||result.state!=='ready'||typeof result.lineCounts!=='object'||!result.lineCounts
    ||!['ok','unknown','rejected'].includes(result.status))return {ok:false,reason:'invalid'}
  if(result.snapshotId!==snapshot)return {ok:false,reason:'version-mismatch'}
  return {ok:true}
}

export function renderCodeCoverage(doc,view,{onJump,onExclusion}={}){
  const root=doc.createElement('section');root.className='code-coverage';root.dataset.snapshot=view.snapshot;root.dataset.profile=view.profile
  for(const r of view.rejected)add(doc,root,'p',`${UNDECIDED}: 取り込み拒否 (${r.reason}${r.regionRef?' '+r.regionRef:''})`,{ccRejected:r.reason})
  const table=add(doc,root,'table','',{cc:'table'});table.className='cc-table'
  const head=doc.createElement('tr');table.append(head)
  for(const h of ['instance',...METRICS])add(doc,head,'th',h)
  for(const row of view.rows){
    const tr=add(doc,table,'tr','',{instance:row.path,depth:String(row.depth)})
    const th=add(doc,tr,'th',row.path)
    if(th.style)th.style.paddingLeft=row.depth+'em'
    for(const k of METRICS){
      const c=row.cells[k]
      add(doc,tr,'td',c.total?(c.percent==null?'不明':c.percent+'%')+` (${c.hit}/${c.hit+c.hit0}`+(c.unmeasured?`, 未計測${c.unmeasured}`:'')+(c.unknown?`, 不明${c.unknown}`:'')+(c.excluded?`, 除外${c.excluded}`:'')+')':'—',
        {metric:k,percent:c.percent==null?'unknown':String(c.percent)})
    }
    const jumpCell=add(doc,tr,'td','',{rowJump:row.path}),seenJumps=new Set()
    for(const it of view.items){
      const inst=it.instance??'(instance unknown)'
      if(!it.jump||!(inst===row.path||inst.startsWith(row.path+'.')))continue
      const key=it.jump.artifactRef+':'+it.jump.line
      if(seenJumps.has(key))continue
      seenJumps.add(key)
      const b=add(doc,jumpCell,'button',`${it.jump.artifactRef} L${it.jump.line}`,{jump:'source'});b.type='button'
      b.onclick=()=>onJump?.(it.jump)
    }
  }
  const breakdown=add(doc,root,'div','',{cc:'breakdown'})
  for(const [metric,details] of Object.entries(view.breakdown))for(const [detail,b] of Object.entries(details)){
    add(doc,breakdown,'div',`${metric} ${detail==='unknown'?UNDECIDED:detail}: hit ${b.hit} / hit 0 ${b.hit0} / 未計測 ${b.unmeasured} / 除外 ${b.excluded} / 不明 ${b.unknown}`,
      {breakdownMetric:metric,breakdownDetail:detail})
  }
  const list=add(doc,root,'ul','',{cc:'items'});list.className='cc-items'
  for(const it of view.items){
    const li=add(doc,list,'li',`${it.metric}${it.detail?' '+it.detail:''}: ${GUTTER_MARK[gutterState([it.state])]}`,{regionId:it.id,state:it.state})
    if(it.jump){
      const b=add(doc,li,'button',`L${it.jump.line}`,{jump:'source'});b.type='button'
      b.onclick=()=>onJump?.(it.jump)
    }else add(doc,li,'span',' 原文位置: 不正または不明 (ジャンプ不可)',{jumpBlocked:'true'})
    if(it.exclusionRef){
      const b=add(doc,li,'button',`除外理由 ${it.exclusionRef} (65章)`,{exclusionRef:it.exclusionRef});b.type='button'
      b.onclick=()=>onExclusion?.(it.exclusionRef)
    }
  }
  const gutter=add(doc,root,'div','',{cc:'gutter'})
  for(const [artifact,lines] of Object.entries(view.gutter)){
    const box=add(doc,gutter,'div','',{gutterArtifact:artifact});add(doc,box,'strong',artifact)
    for(const line of Object.keys(lines).map(Number).sort((a,b)=>a-b)){
      const row=add(doc,box,'div','',{line:String(line)});add(doc,row,'span',String(line))
      for(const k of METRICS)if(lines[line][k])add(doc,row,'span',` ${k} ${GUTTER_MARK[lines[line][k]]}`,{metric:k,gutterState:lines[line][k]})
      const b=add(doc,row,'button','原文へ',{jump:'source'});b.type='button'
      b.onclick=()=>onJump?.({artifactRef:artifact,line})
    }
  }
  return root
}

export function setupCodeCoverage(button,{request,snapshot,currentSnapshot=()=>snapshot.snapshotId,jump,waivers=()=>[],profileId}){
  const dialog=document.createElement('dialog')
  dialog.id='code-coverage-view';dialog.className='decision-preview';dialog.setAttribute('aria-label','Code Coverage')
  dialog.innerHTML='<header><strong>Code Coverage</strong><button data-cc-reload>再読込</button><button data-close>閉じる</button></header>'+
    '<label>Run <select data-cc-run><option value="">自動選択</option></select></label>'+
    '<p role="status" data-cc-status></p><div data-cc-body></div><div data-cc-waiver></div>'
  document.body.append(dialog)
  const status=dialog.querySelector('[data-cc-status]'),body=dialog.querySelector('[data-cc-body]'),waiverHost=dialog.querySelector('[data-cc-waiver]')
  const runSelect=dialog.querySelector('[data-cc-run]')
  const jumpLog=[]
  dialog.dataset.ccJumpLog='[]'
  let active=null
  const showWaiver=async ref=>{
    waiverHost.replaceChildren()
    const waiver=waivers().find(w=>w.id===ref||w.targetId===ref)
    if(!waiver){add(document,waiverHost,'p',`${UNDECIDED}: 65章のWaiver記録が見つかりません (${ref})`,{ccWaiverMissing:ref});return}
    const {evaluateWaivers,renderWaivers}=await import('../verification-plan/verification-waiver.mjs')
    renderWaivers(waiverHost,evaluateWaivers([waiver],[],{profileId,now:new Date().toISOString(),digests:{}}))
  }
  const load=async()=>{
    active?.abort()
    const controller=active=new AbortController(),asked=currentSnapshot()
    status.textContent='取得中…';dialog.dataset.ccStale='true'
    publishCoverageGutter(asked,profileId,{})
    try{
      const selected=runSelect.value
      const query=selected?'?'+new URLSearchParams({run:selected}):''
      const response=await request(`/api/code-coverage/${asked}${query}`,{signal:controller.signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      if(!response.ok)throw new Error(response.status===409?'スナップショットを再読込してください':'取得できません')
      const data=await response.json()
      if(controller.signal.aborted||asked!==currentSnapshot())return
      if(!acceptCodeCoverageResponse(data,asked).ok)throw new Error('版が一致しない応答を破棄しました')
      dialog.dataset.ccVersion=data.snapshotId;dialog.dataset.ccStale='false'
      body.replaceChildren();waiverHost.replaceChildren()
      runSelect.replaceChildren()
      const option=(value,label)=>{const el=document.createElement('option');el.value=value;el.textContent=label;runSelect.append(el)}
      option('','自動選択')
      for(const id of data.runs||[])option(id,id)
      runSelect.value=(data.runs||[]).includes(selected)?selected:''
      runSelect.hidden=!(data.runs||[]).length
      const diagnostics=(data.diagnostics||[]).map(d=>`${d.file||d.runId||''} ${d.reason}`).join(' / ')
      if(data.status!=='ok'||!data.report){status.textContent=`${UNDECIDED}: ${data.reason||''}`+(diagnostics?' / '+diagnostics:'');return}
      status.textContent=`候補表示 (profile ${data.profileId})`
      if(diagnostics)status.textContent+=' / '+diagnostics
      const view=buildCoverageView(data.report,{snapshot:data.snapshotId,profile:data.profileId,lineCounts:data.lineCounts,waiverIds:data.approvedExclusions||[]})
      publishCoverageGutter(asked,data.profileId,view.gutter)
      body.append(renderCodeCoverage(document,view,{
        onJump:target=>{jumpLog.push(target);dialog.dataset.ccJumpLog=JSON.stringify(jumpLog);dialog.close();jump?.(target)},
        onExclusion:showWaiver}))
    }catch(error){
      if(error.name!=='AbortError'){status.textContent=error.message;body.replaceChildren()}
    }
  }
  dialog.querySelector('[data-close]').onclick=()=>dialog.close()
  dialog.querySelector('[data-cc-reload]').onclick=load
  runSelect.onchange=load
  button.onclick=()=>{dialog.showModal();load()}
}

