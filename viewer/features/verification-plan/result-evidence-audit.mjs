// Interpret recorded evidence conservatively. This does not create verdicts.
export function auditEvidence(run = {}) {
  const notes = []
  const synthetic = run.provenance === 'synthetic' || run.freshness === 'demo'
  const current = run.freshness === 'current' && !synthetic
  if (synthetic) notes.push('合成データです。現行の検証証跡には使用できません。')
  else if (!current) notes.push('現行版の証跡として確認できません。')
  if (run.commandCheck !== 'matched') notes.push('コマンド記録の一致を確認できません。')
  if (!run.artifactId) notes.push('原文への参照が記録されていません。')
  if (run.status === 'pass') notes.push('記録された PASS です。Checker の非空比較や義務充足は別途確認してください。')
  if (run.resultAudit?.status === 'SUSPECT') notes.push('PASS の証跡に要確認事項があります。記録された結果は独立した判定です。')
  for(const reason of run.resultAudit?.reasons||[]){
    const labels={synthetic:'合成データです。',noncurrent:'現行版の証跡ではありません。',
      command_unverified:'コマンド記録が未照合です。',source_locator_missing:'原文範囲が不足しています。',
      contradictory_run_verdicts:'同じ Run・チェックポイントに PASS と FAIL が記録されています。',
      comparison_counts_not_recorded:'非空比較数と終了時の未比較数は記録されていません。'}
    if(labels[reason])notes.push(labels[reason])
  }
  if (run.status === 'fail') notes.push('FAIL は観測結果です。原因は未確定です。')
  return {current, synthetic, notes}
}

export function checkpointAuditLabel(audit){
  if(audit?.status==='SUSPECT')return 'PASS 証跡に要確認事項'
  if(audit?.status==='UNVERIFIED')return 'PASS の非空比較は未確認'
  return ''
}

function flatten(manifest) {
  const result = new Map()
  for (const key of ['id','revision','runId','profileId','seed','startedAt','endedAt','provenance','commandArtifactId',
    'snapshotId','instanceId','specDigest','rtlDigest','tbDigest','timebase','clockDomain',
    'compileConfiguration','elaborationConfiguration','test','exitStatus','artifactDigest','collectionScope',
    'synthetic'])
    result.set(key, manifest?.[key])
  result.set('artifacts', Array.isArray(manifest?.artifacts) ? [...manifest.artifacts].sort() : undefined)
  for (const key of ['name','version']) result.set('tool.' + key, manifest?.tool?.[key])
  for (const key of Object.keys(manifest?.inputs || {}).sort())
    result.set('inputs.' + key, manifest.inputs[key])
  return result
}

function stable(value){
  if(Array.isArray(value))return value.map(stable)
  if(value&&typeof value==='object')return Object.fromEntries(Object.keys(value).sort().map(k=>[k,stable(value[k])]))
  return value
}

export function compareEvidenceRuns(a, b) {
  const left = flatten(a?.manifest), right = flatten(b?.manifest)
  const keys = new Set([...left.keys(), ...right.keys()])
  return Array.from(keys, key => {
    const x = left.get(key), y = right.get(key)
    const missing = x == null || y == null
    return {key, left:x, right:y, state:missing ? 'unknown' :
      JSON.stringify(stable(x)) === JSON.stringify(stable(y)) ? 'same' : 'changed'}
  })
}

// Compare the recorded reproduction conditions for the same checkpoint. RTL is
// allowed to change during a retest, and is reported separately in the diff.
export function assessRetestConditions(before, after) {
  if (!before || !after) return {state:'unknown', differences:[], missing:['run']}
  const fields = [
    ['patternId', before.patternId, after.patternId],
    ['checkpointId', before.checkpointId, after.checkpointId],
    ['profileId', before.profileId, after.profileId],
    ['seed', before.manifest?.seed, after.manifest?.seed],
    // A changed simulator configuration or timebase changes reproduction
    // conditions even if the seed and source digests are unchanged.
    ...['test','instanceId','compileConfiguration','elaborationConfiguration','timebase','clockDomain']
      .map(key=>[key,before.manifest?.[key],after.manifest?.[key]]),
    ['tool.name', before.manifest?.tool?.name, after.manifest?.tool?.name],
    ['tool.version', before.manifest?.tool?.version, after.manifest?.tool?.version],
    ...['specDigest','testDigest','traceDigest','profileDigest','commandDigest'].map(key =>
      ['inputs.'+key, before.manifest?.inputs?.[key], after.manifest?.inputs?.[key]])
  ]
  const missing = [], differences = []
  for (const [key, left, right] of fields) {
    if (left == null || right == null || left === '' || right === '') missing.push(key)
    else if (JSON.stringify(stable(left)) !== JSON.stringify(stable(right))) differences.push(key)
  }
  if (!before.runId || !after.runId) missing.push('runId')
  else if (before.runId === after.runId) differences.push('runId（同一 Run）')
  return {state:differences.length?'different':missing.length?'unknown':'matched', differences, missing}
}

export function renderEvidenceAudit(run) {
  const list = document.createElement('ul')
  list.setAttribute('aria-label','証跡確認事項')
  for (const note of auditEvidence(run).notes) {
    const item = document.createElement('li')
    item.textContent = note
    list.append(item)
  }
  return list
}

export function displayEvidenceValue(value) {
  return value == null ? '未記録' : typeof value === 'object' ? JSON.stringify(value) : String(value)
}

export function mountLogComparison(host,runs,{snapshot,lookup,open,signal}){
  const panel=document.createElement('details'),title=document.createElement('summary')
  title.textContent='証跡ログを左右で確認'
  const grid=document.createElement('div')
  grid.style.cssText='display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px'
  panel.append(title,grid);host.append(panel)
  let pending
  const stop=()=>pending?.abort()
  signal.addEventListener('abort',stop,{once:true})
  const sides=runs.map(run=>{
    const file=lookup(run.artifactId),s=run.span
    const section=document.createElement('section'),label=document.createElement('strong')
    label.textContent=run.recordId+' · '+run.status+' · '+run.freshness
    section.append(label);grid.append(section)
    const text=document.createElement('pre')
    text.style.cssText='overflow:auto;max-height:18rem;white-space:pre;margin:4px 0'
    section.append(text)
    if(file?.artifactKind!=='log'||!file.hash||!s||run.freshness!=='current'||run.provenance==='synthetic'||
       !/\.(log|txt|json|jsonl|csv|out)$/i.test(file.path)){
      text.textContent='現行のログ範囲を確認できません。';return null
    }
    const jump=document.createElement('button')
    jump.textContent=file.path+' L'+s.startLine+'–'+s.endLine
    jump.onclick=()=>open(file.id,s.startLine,s)
    section.insertBefore(jump,text)
    const prev=document.createElement('button'),next=document.createElement('button')
    prev.textContent='前の範囲';next.textContent='次の範囲'
    section.append(prev,next)
    let first=s.startLine
    prev.onclick=()=>{first=Math.max(s.startLine,first-32);load()}
    next.onclick=()=>{first+=32;load()}
    return {text,range(){
      const last=Math.min(first+32,s.endLine)
      prev.disabled=first===s.startLine;next.disabled=last===s.endLine
      return {artifact:file.id,hash:file.hash,span:{startLine:first,startColumn:first===s.startLine?s.startColumn:1,
        endLine:last,endColumn:last===s.endLine?s.endColumn:1}}
    }}
  }).filter(Boolean)
  async function load(){
    stop()
    if(!sides.length||signal.aborted)return
    const owner=pending=new AbortController(),ranges=sides.map(side=>side.range())
    for(const side of sides)side.text.textContent='取得中…'
    try{
      const response=await fetch('/api/v1/source-range-batch',{method:'POST',signal:owner.signal,
        headers:{'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
        body:JSON.stringify({snapshotId:snapshot.snapshotId,ranges})})
      if(!response.ok)throw Error('ログの版または範囲を確認してください。')
      const data=await response.json()
      if(owner.signal.aborted)return
      if(data.snapshotId!==snapshot.snapshotId)throw Error('ログの版が変わりました。')
      sides.forEach(({text},i)=>{
        const row=data.items?.[i]
        text.textContent=row?.index===i&&row.status==='ok'?'L'+ranges[i].span.startLine+'\n'+row.text:'範囲を取得できません。原文を開いてください。'
      })
    }catch(error){if(!owner.signal.aborted)for(const side of sides)side.text.textContent=error.message}
  }
  panel.ontoggle=()=>panel.open?load():stop()
  return ()=>{panel.ontoggle=null;stop();signal.removeEventListener('abort',stop)}
}
