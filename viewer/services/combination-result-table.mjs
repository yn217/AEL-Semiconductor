// Shared by the planner and the opt-in browser performance probe.
export function renderCombinationRows({head,body,detail},r,{selected=null,onSelect=()=>{},onSourceJump=()=>{}}={}){
  const doc=head.ownerDocument, element=tag=>doc.createElement(tag)
  head.replaceChildren();body.replaceChildren();detail.replaceChildren()
  const tr=element('tr')
  for(const label of ['行',...r.domains,...r.targets,'定義状態','到達性','レビュー']){
    const th=element('th');th.textContent=label;tr.append(th)
  }
  head.append(tr)
  for(const row of r.rows){
    const line=element('tr'),pick=element('button')
    pick.textContent=row.index;pick.onclick=()=>{
      onSelect(row.index)
      detail.replaceChildren();const pre=element('pre');pre.textContent=JSON.stringify(row,null,2);detail.append(pre)
      const refs=new Set([...row.excludedBy,...(row.constraintUnknown||[])])
      for(const out of row.outputs)for(const id of [...out.matchedRequirementRefs,...out.unresolvedReferences]){
        const req=r.requirements[id]
        if(req){const block=element('pre');block.textContent=JSON.stringify(req,null,2);detail.append(block)
          for(const ref of [...req.evidenceRefs,...(req.priorityEvidenceRefs||[])])refs.add(ref)}
      }
      for(const ref of refs){const ev=r.evidence[ref];if(!ev)continue
        const p=element('p');p.textContent=ev.quote;detail.append(p)
        const span=ev.sourceLocator,button=element('button');button.textContent='原文へ · '+ref
        button.disabled=![span?.startLine,span?.startColumn,span?.endLine,span?.endColumn].every(Number.isSafeInteger)
        button.onclick=()=>onSourceJump({artifact:ev.artifactId,hash:ev.sourceHash,span});detail.append(button)
      }
    }
    const first=element('td');first.append(pick);line.append(first)
    const outs=new Map(row.outputs.map(o=>[o.target,o]))
    const values=[...r.domains.map(d=>row.assignments[d]??'未指定'),...r.targets.map(t=>{
      const o=outs.get(t);return !o?'対象外':o.value===null?o.definitionState:String(o.value)
    }),row.rowState,row.reachability,row.reviewState]
    for(const value of values){const td=element('td');td.textContent=String(value);line.append(td)}
    body.append(line)
    if(selected===row.index)pick.click()
  }
}
