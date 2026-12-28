// DOM view for the signal path overlay (docs/75 §6.3). Renders lists only; it never draws wiring.
import {overlayPath,editorConnection,endpointKey,endpointTraceSelection} from './signal-dataflow.mjs'

const UNDECIDED='未判定'
const label=v=>v==='unknown'||!v?UNDECIDED:v

export function mountSignalDataflowView({root,doc,diagram,path,snapshotId,profileId,onSource,onTrace,operationLog=[],selectedDependencyRefs}){
  const el=(tag,attrs={},text)=>{
    const n=doc.createElement(tag)
    for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v)
    if(text!==undefined)n.textContent=text
    return n
  }
  const mismatch=path&&((path.snapshotId!==undefined&&path.snapshotId!==snapshotId)||
    (path.profileId!==undefined&&path.profileId!==profileId))
  root.setAttribute('data-signal-dataflow','')
  const parts=[]
  const conn=editorConnection()
  parts.push(el('p',{'data-editor-connection':conn.available?'available':'pending'},
    conn.available?'既存図エディタ: 接続済み':'既存図エディタ: 未接続（保留: '+conn.reason+'）'))
  if(mismatch){
    root.setAttribute('data-state','stale')
    parts.push(el('p',{'data-stale':''},'版またはprofileが一致しないため経路を表示しません'))
    root.replaceChildren(...parts)
    return {state:'stale'}
  }
  const o=overlayPath(diagram,path)
  const state=['loading','partial','error'].includes(path?.status)?path.status:
    (path?.edges||[]).length?'ready':'empty'
  root.setAttribute('data-state',state)
  const hl=el('ul',{'data-highlight-list':''})
  const dependencies=new Map((path?.edges||[]).map(e=>[e.dependencyRef,e]))
  for(const h of o.highlightEdges){
    if(selectedDependencyRefs&&!selectedDependencyRefs.has(h.dependencyRef))continue
    const dep=dependencies.get(h.dependencyRef)
    hl.append(el('li',{'data-highlight-edge':h.edgeId,'data-certainty':h.certainty,'data-kind':h.kind},
      `${h.dependencyRef} ${label(h.kind)} ${label(h.certainty)}`+
      (dep?.guardRefs?.length?' 条件: '+dep.guardRefs.map(g=>path.guardLabels?.[g]||g).join(', ')+'（選択状態は未判定）':'')))
  }
  parts.push(hl)
  const endpoints=el('ul',{'data-endpoints':''})
  const seen=new Set()
  for(const dep of path?.edges||[]){
    for(const ep of [dep.fromEndpoint,dep.toEndpoint]){
      const key=endpointKey(ep), identity=JSON.stringify([key,ep?.range,ep?.dynamic,ep?.reversed])
      if(!key||seen.has(identity))continue
      seen.add(identity)
      const row=el('li',{'data-endpoint-id':key},key)
      if(ep?.range)row.append(el('span',{'data-slice':ep.range.join(':')},' ['+ep.range.join(':')+']'))
      const selection=endpointTraceSelection(ep)
      if(onTrace&&selection){
        const trace=el('button',{},'この信号から追跡')
        trace.type='button';trace.onclick=()=>onTrace(ep,selection);row.append(trace)
      }
      endpoints.append(row)
    }
    for(const guard of dep.guardRefs||[])
      endpoints.append(el('li',{'data-guard-ref':guard},'条件: '+(path.guardLabels?.[guard]||guard)+'（選択状態は未判定）'))
  }
  parts.push(endpoints)
  const un=el('ul',{'data-unsupported-list':''})
  for(const u of o.unsupported)
    un.append(el('li',{'data-unsupported':u.dependencyRef,'data-reason':u.reason,'data-certainty':u.certainty},
      `未対応 ${u.dependencyRef}: ${endpointKey(u.fromEndpoint)??UNDECIDED} -> ${endpointKey(u.toEndpoint)??UNDECIDED} (${u.reason}) ${label(u.kind)} ${label(u.certainty)}`))
  parts.push(un)
  if(typeof onSource==='function'){
    const sources=el('div',{'data-source-links':''})
    for(const dep of path?.edges||[])for(const span of dep.sourceSpans||[]){
      const button=el('button',{'data-source-jump':dep.dependencyRef},'原文へ: '+dep.dependencyRef)
      button.addEventListener('click',()=>onSource(span,dep))
      sources.append(button)
    }
    parts.push(sources)
  }
  const log=el('ul',{'data-operation-log':''})
  for(const entry of operationLog)log.append(el('li',{},String(entry.label??entry)))
  parts.push(log)
  root.replaceChildren(...parts)
  return {state:root.getAttribute('data-state'),overlay:o}
}
