// DOM view for the signal path overlay (docs/75 §6.3). Renders lists only; it never draws wiring.
import {overlayPath,editorConnection} from './signal-dataflow.mjs'

const UNDECIDED='未判定'
const label=v=>v==='unknown'||!v?UNDECIDED:v

export function mountSignalDataflowView({root,doc,diagram,path,snapshotId,profileId}){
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
  root.setAttribute('data-state',(path?.edges||[]).length?'ready':'empty')
  const hl=el('ul',{'data-highlight-list':''})
  for(const h of o.highlightEdges)
    hl.append(el('li',{'data-highlight-edge':h.edgeId,'data-certainty':h.certainty,'data-kind':h.kind},
      `${h.dependencyRef} ${label(h.kind)} ${label(h.certainty)}`))
  parts.push(hl)
  const un=el('ul',{'data-unsupported-list':''})
  for(const u of o.unsupported)
    un.append(el('li',{'data-unsupported':u.dependencyRef,'data-reason':u.reason,'data-certainty':u.certainty},
      `未対応 ${u.dependencyRef}: ${u.fromEndpoint} -> ${u.toEndpoint} (${u.reason}) ${label(u.kind)} ${label(u.certainty)}`))
  parts.push(un)
  root.replaceChildren(...parts)
  return {state:root.getAttribute('data-state'),overlay:o}
}
