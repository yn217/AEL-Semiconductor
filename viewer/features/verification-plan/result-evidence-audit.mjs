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
  for (const key of ['runId','profileId','seed','startedAt','endedAt','provenance','commandArtifactId',
    'snapshotId','instanceId','specDigest','rtlDigest','tbDigest','timebase','clockDomain',
    'compileConfiguration','elaborationConfiguration','test','exitStatus','artifactDigest','collectionScope',
    'synthetic'])
    result.set(key, manifest?.[key])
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
