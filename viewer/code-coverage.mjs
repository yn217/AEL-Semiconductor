// Code coverage view model (docs/58 §9.4). Pure: no fetch, no inferred PASS, no cross-metric averages.
export const METRICS=['line','statement','branch','condition','toggle','fsm']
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

function regionState(m,located){
  if(!m||m.status==='unmeasured')return 'unmeasured'
  if(m.exclusionRef)return 'excluded'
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

export function buildCoverageView(report,{snapshot,profile,lineCounts={}}={}){
  const rejected=[], regions=new Map(), seen=new Set(), measures=new Map()
  const context=report?.snapshot===snapshot&&report?.profile===profile
  if(!context)rejected.push({reason:'snapshot-or-profile-mismatch',snapshot:report?.snapshot,profile:report?.profile})
  for(const m of context?report.measurements||[]:[]){
    const key=report.runId+'\0'+m.regionRef
    if(seen.has(key)){rejected.push({reason:'duplicate-measurement',regionRef:m.regionRef});continue}
    seen.add(key);measures.set(m.regionRef,m)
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
    const target=jumpTarget(r,lineCounts), m=measures.get(r.id)
    const state=regionState(m,!!target)
    const inst=typeof r.instanceRef==='string'&&r.instanceRef?r.instanceRef:null
    const parts=inst?inst.split('.'):['(instance unknown)']
    for(let i=1;i<=parts.length;i++)cellOf(parts.slice(0,i).join('.'),r.metricKind)[state]++
    items.push({id:r.id,metric:r.metricKind,instance:inst,state,detail:OUTCOME[r.metricKind]?r[OUTCOME[r.metricKind]]??null:null,
      exclusionRef:m?.exclusionRef??null,hitCount:m?.hitCount??null,jump:target})
    if(target){
      const lines=(raw[target.artifactRef]??={})
      for(let l=r.sourceSpans[0].startLine;l<=r.sourceSpans[0].endLine;l++)((lines[l]??={})[r.metricKind]??=[]).push(state)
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

export function renderCodeCoverage(doc,view,onJump){
  const root=doc.createElement('section');root.className='code-coverage';root.dataset.snapshot=view.snapshot;root.dataset.profile=view.profile
  const table=doc.createElement('table');table.className='cc-table'
  const head=table.createTHead().insertRow();for(const h of ['instance',...METRICS])head.appendChild(doc.createElement('th')).textContent=h
  const body=table.createTBody()
  for(const row of view.rows){
    const tr=body.insertRow();tr.dataset.instance=row.path
    const th=tr.insertCell();th.textContent=row.path;th.style.paddingLeft=row.depth+'em'
    for(const k of METRICS){
      const c=row.cells[k],td=tr.insertCell();td.dataset.metric=k
      td.textContent=c.total?(c.percent==null?'不明':c.percent+'%')+` (${c.hit}/${c.hit+c.hit0}`+(c.unmeasured?`, 未計測${c.unmeasured}`:'')+(c.unknown?`, 不明${c.unknown}`:'')+(c.excluded?`, 除外${c.excluded}`:'')+')':'—'
    }
  }
  root.appendChild(table)
  const list=doc.createElement('ul');list.className='cc-items'
  for(const it of view.items){
    const li=doc.createElement('li');li.dataset.regionId=it.id;li.dataset.state=it.state
    li.textContent=`${it.metric}${it.detail?' '+it.detail:''}: ${GUTTER_MARK[gutterState([it.state])]}`+(it.exclusionRef?` (理由 ${it.exclusionRef})`:'')
    if(it.jump&&onJump){const b=doc.createElement('button');b.type='button';b.textContent=`L${it.jump.line}`;b.onclick=()=>onJump(it.jump);li.appendChild(b)}
    list.appendChild(li)
  }
  root.appendChild(list)
  return root
}
