// DOM view for the signal path overlay (docs/75 §6.3). Renders lists only; it never draws wiring.
import {overlayPath,editorConnection,endpointKey,endpointTraceSelection} from './signal-dataflow.mjs'

const UNDECIDED='未判定'
const label=v=>v==='unknown'||!v?UNDECIDED:v

// Keep large dependency searches navigable without mounting every source link.
export function signalFlowPage(items,offset=0,size=100){
  const start=Math.max(0,Math.min(offset,Math.max(0,Math.floor((items.length-1)/size)*size)))
  return {items:items.slice(start,start+size),offset:start,total:items.length,
    previous:start?Math.max(0,start-size):null,next:start+size<items.length?start+size:null}
}

export function mountSignalDataflowView({root,doc,diagram,path,snapshotId,profileId,onSource,onTrace,operationLog=[],selectedDependencyRefs}){
  const el=(tag,attrs={},text)=>{
    const n=doc.createElement(tag)
    for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v)
    if(text!==undefined)n.textContent=text
    return n
  }
  function paged(host,items,render,offset=0){
    const page=signalFlowPage(items,offset)
    host.replaceChildren(...page.items.map(render))
    if(page.previous===null&&page.next===null)return
    const nav=el('nav',{'aria-label':'信号追跡の表示ページ'})
    const prev=el('button',{},'前へ'),next=el('button',{},'次へ')
    prev.type=next.type='button';prev.disabled=page.previous===null;next.disabled=page.next===null
    prev.onclick=()=>{if(page.previous!==null)paged(host,items,render,page.previous)}
    next.onclick=()=>{if(page.next!==null)paged(host,items,render,page.next)}
    nav.append(prev,el('span',{},(page.offset+1)+'–'+(page.offset+page.items.length)+' / '+page.total),next)
    if(host.tagName==='UL'){const row=el('li');row.append(nav);host.append(row)}
    else host.append(nav)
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
  paged(hl,o.highlightEdges.filter(h=>!selectedDependencyRefs||selectedDependencyRefs.has(h.dependencyRef)),h=>{
    const dep=dependencies.get(h.dependencyRef)
    return el('li',{'data-highlight-edge':h.edgeId,'data-certainty':h.certainty,'data-kind':h.kind},
      `${h.dependencyRef} ${label(h.kind)} ${label(h.certainty)}`+
      (dep?.guardRefs?.length?' 条件: '+dep.guardRefs.map(g=>path.guardLabels?.[g]||g).join(', ')+'（選択状態は未判定）':''))
  })
  parts.push(hl)
  const endpoints=el('ul',{'data-endpoints':''})
  const seen=new Set(),endpointRows=[],guards=new Set()
  for(const dep of path?.edges||[]){
    for(const ep of [dep.fromEndpoint,dep.toEndpoint]){
      const key=endpointKey(ep), identity=JSON.stringify([key,ep?.range,ep?.dynamic,ep?.reversed])
      if(!key||seen.has(identity))continue
      seen.add(identity)
      endpointRows.push({ep,key})
    }
    for(const guard of dep.guardRefs||[])if(!guards.has(guard)){
      guards.add(guard);endpointRows.push({guard})
    }
  }
  paged(endpoints,endpointRows,({ep,key,guard})=>{
    if(guard)return el('li',{'data-guard-ref':guard},'条件: '+(path.guardLabels?.[guard]||guard)+'（選択状態は未判定）')
    const row=el('li',{'data-endpoint-id':key},key)
    if(ep?.range)row.append(el('span',{'data-slice':ep.range.join(':')},' ['+ep.range.join(':')+']'))
    const selection=endpointTraceSelection(ep)
    if(onTrace&&selection){
      const trace=el('button',{},'この信号から追跡')
      trace.type='button';trace.onclick=()=>onTrace(ep,selection);row.append(trace)
    }
    return row
  })
  parts.push(endpoints)
  const un=el('ul',{'data-unsupported-list':''})
  for(const u of o.unsupported)
    un.append(el('li',{'data-unsupported':u.dependencyRef,'data-reason':u.reason,'data-certainty':u.certainty},
      `未対応 ${u.dependencyRef}: ${endpointKey(u.fromEndpoint)??UNDECIDED} -> ${endpointKey(u.toEndpoint)??UNDECIDED} (${u.reason}) ${label(u.kind)} ${label(u.certainty)}`))
  parts.push(un)
  if(typeof onSource==='function'){
    const sources=el('div',{'data-source-links':''})
    const links=[],seenSources=new Set()
    for(const dep of path?.edges||[])for(const span of dep.sourceSpans||[]){
      const key=JSON.stringify([dep.dependencyRef,span])
      if(seenSources.has(key))continue
      seenSources.add(key);links.push({dep,span})
    }
    paged(sources,links,({dep,span})=>{
      const button=el('button',{'data-source-jump':dep.dependencyRef},'原文へ: '+dep.dependencyRef+
        ' · '+(span.artifactId||'')+' L'+(span.startLine||'?'))
      button.addEventListener('click',()=>onSource(span,dep))
      return button
    })
    parts.push(sources)
  }
  const log=el('ul',{'data-operation-log':''})
  for(const entry of operationLog)log.append(el('li',{},String(entry.label??entry)))
  parts.push(log)
  root.replaceChildren(...parts)
  return {state:root.getAttribute('data-state'),overlay:o}
}
