// Renders Core results (dft_contract.py build_view) as table models. No judgement here: unknown stays unknown.
const cell=v=>v===undefined||v===null||v===''?'unknown':Array.isArray(v)?v.join(', '):String(v)
const table=(columns,rows)=>({columns,rows:rows.map(r=>({id:r.id,anchorRef:r.anchorRef,span:r.span,cells:columns.map(c=>cell(r[c]))}))})
export function dftTables(view){
  if(!view||!view.modes)throw new Error('dft view required')
  return {
    profile:view.profile,snapshot:view.snapshot,
    modes:table(['id','kind','entryConditions','exitConditions','clockRefs','resetRules','scanEnableRule'],view.modes.rows),
    chains:table(['id','modeRef','clockDomainRef','elementCount','phases'],view.chains.rows),
    memories:table(['id','status','testRefs'],view.memories.rows),
    report:table(['id','memoryRef','result'],view.report.rows),
    findings:[...view.modes.findings,...view.chains.findings,...view.memories.findings,...view.report.findings]
  }
}
export function selectDftRow(tables,section,id){
  const row=tables[section]?.rows.find(r=>r.id===id)
  return row?{id:row.id,anchorRef:row.anchorRef??null,span:row.span??null}:null
}
