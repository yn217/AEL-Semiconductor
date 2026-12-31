// Draft inspection for the local snapshot. A Review record by itself is not
// sufficient to establish approval: its target/profile digests need Core checks.
function group(map, key, value) {
  if (!map.has(key)) map.set(key, [])
  map.get(key).push(value)
}

function inspect(records, profile) {
  const entities = new Map(records.map(item => [item.id, item]))
  const resolved = trace => (trace.relation !== 'implemented_by' || !!trace.anchors?.length) &&
    (trace.anchors || []).every(anchor => entities.get(anchor.anchorId)?.valid === true)
  const approved = trace => trace.reviewState === 'approved' && resolved(trace)
  const candidatePatternLink = (direct, patternId, fieldId) => direct.some(t => t.relation === 'verified_by' &&
    t.reviewState !== 'approved' && (patternId === undefined || t.to.id === patternId) &&
    (fieldId === undefined || !t.to.fieldId || t.to.fieldId === fieldId))
  const obligations = new Map(), links = new Map(), checkpoints = new Map(), runs = new Map(), measured = new Map()
  const requirements = []
  for (const item of records) {
    if (item.lifecycle === 'deprecated') continue
    switch (item.kind) {
      case 'Requirement':
        if (item.verificationScope === 'leaf' && item.applicability.profiles.includes(profile))
          requirements.push(item)
        break
      case 'VerificationObligation':
        if (item.profileId === profile) group(obligations, item.requirementId, item)
        break
      case 'Trace':
        if (item.reviewState!=='rejected' && item.scope.includes(profile)) group(links, item.from.id, item)
        break
      case 'VerificationPattern':
        if (item.profiles.includes(profile)) {
          for (const cp of item.expected) {
            for (const key of cp.obligationRefs) group(checkpoints, key, {pattern: item, cp})
          }
        }
        break
      case 'EvidenceRun':
        for (const result of item.results)
          group(runs, result.patternId + '/' + result.checkpointId, {
            run:item.profileId === profile ? item : {...item, freshness:'other_profile'}, result})
        if (item.profileId === profile) {
          if(item.freshness==='current'&&item.provenance!=='synthetic')for(const m of item.coverageMeasurements||[]){
            const art=entities.get(m.artifactId)
            if(art?.artifactKind==='coverage'&&art.contentHash===m.contentHash)
              group(measured,m.requirementId,{runId:item.runId,artifactId:m.artifactId,metric:m.metric,covered:m.covered,total:m.total})
          }
        }
        break
    }
  }
  for(const values of measured.values())values.sort((a,b)=>a.runId.localeCompare(b.runId)||
    a.artifactId.localeCompare(b.artifactId)||a.metric.localeCompare(b.metric))
  const rows = []
  for (const req of requirements.sort((a, b) => a.id.localeCompare(b.id))) {
    const registered = obligations.get(req.id) || []
    for (const ac of req.acceptance) {
      const targets = registered.filter(o => o.acceptanceId === ac.id)
      // Missing registrations must remain visible, even when no obligation exists.
      if (!targets.length) targets.push(null)
      const direct = (links.get(req.id) || []).filter(t => !t.from.fieldId || t.from.fieldId === ac.id)
      for (const ob of targets) {
        const flags = new Set()
        const applicable = ob?.applicability === 'applicable'
        const approvedNA = ob?.naApproved === true
        if (!applicable && !approvedNA) flags.add('適用未決')
        if (!ob) flags.add('義務未登録')
        if (ob?.applicability === 'NA') flags.add(approvedNA ? '対象外・承認済み' : '対象外の申請')
        const cps = checkpoints.get(ob?.id) || []
        const related = new Set(direct)
        const observations = []
        const executionEvidence = []
        const implementation = []
        const details = []
        for (const {pattern, cp} of cps) {
          const linked = direct.some(t => approved(t) && t.relation === 'verified_by' && t.to.id === pattern.id &&
            (!t.to.fieldId || t.to.fieldId === cp.id))
          if (!approvedNA && !linked) flags.add(candidatePatternLink(direct, pattern.id, cp.id) ? 'パターン候補のみ' : 'パターン未リンク')
          const key = pattern.id + '/' + cp.id
          const support = (links.get(pattern.id) || []).filter(t => !t.from.fieldId || t.from.fieldId === cp.id)
          for (const trace of support) related.add(trace)
          const check = support.filter(t => approved(t) && t.relation === 'observed_by' && t.from.fieldId === cp.id)
          if (!approvedNA && !check.length) flags.add('観測未リンク')
          const evidence = runs.get(key) || []
          executionEvidence.push({patternId: pattern.id, checkpointId: cp.id,
            runs: evidence.map(({run, result}) => ({runId: run.runId, profileId:run.profileId, freshness: run.freshness || 'unknown',
              provenance: run.provenance, status: result.status, artifactId: result.artifactId,
              artifactValid: entities.get(result.artifactId)?.kind === 'Artifact'}))})
          if (!approvedNA && !evidence.some(e => e.run.freshness === 'current' && e.run.provenance !== 'synthetic' &&
            e.result.status !== 'not_run')) flags.add('未実施')
          for (const {run, result} of evidence) {
            const synthetic = run.provenance === 'synthetic'
            if (synthetic) flags.add('DEMO')
            if (result.status === 'fail' && !synthetic && run.freshness === 'current' &&
                entities.get(result.artifactId)?.kind === 'Artifact') flags.add('FAIL 記録')
            observations.push((synthetic ? 'DEMO ' : (run.freshness||'版未照合')+' ') + result.status.toUpperCase())
            details.push(run.runId + ' · ' + key + ' · ' + result.status + ' · ' + result.reason)
          }
          details.push(key + '　' + cp.expected + '　' + (check.length ? check.map(t => t.id).join(', ') : '観測未リンク'))
        }
        if (!approvedNA && !cps.length) flags.add('期待未登録')
        if (!approvedNA && (!cps.length || !cps.every(({pattern, cp}) => {
          const current = (runs.get(pattern.id + '/' + cp.id) || []).filter(
            e => e.run.provenance !== 'synthetic' && e.run.freshness === 'current')
          if (current.length !== 1) return false
          const result = current[0].result
          return ['pass', 'fail'].includes(result.status) && entities.get(result.artifactId)?.kind === 'Artifact'
        }))) flags.add('証跡不足')
        const counts = new Map()
        for (const trace of related) {
          const kind = entities.get(trace.to.id)?.artifactKind
          if (!kind) continue
          const current = resolved(trace)
          if (kind === 'rtl' && trace.relation === 'implemented_by' && direct.includes(trace)) {
            implementation.push({traceId: trace.id, artifactId: trace.to.id, reviewState: trace.reviewState || 'proposed',
              state: current && approved(trace) ? 'confirmed' : !current ? 'unresolved' : 'candidate'})
          }
          if (!approvedNA && !current) flags.add('範囲未解決')
          if (current && trace.reviewState === 'approved' && (kind !== 'rtl' || trace.relation === 'implemented_by')) {
            counts.set(kind, (counts.get(kind) || 0) + 1)
          }
          details.push(trace.id + ' → ' + trace.to.id + '　' + (current ? trace.reviewState||'候補' : '範囲未解決'))
        }
        if (!approvedNA && !counts.has('rtl') && req.requiredRelations.includes('implemented_by')) {
          flags.add('RTL 不足')
          if ([...related].some(t => t.relation === 'implemented_by' && t.reviewState !== 'approved' &&
            entities.get(t.to.id)?.artifactKind === 'rtl')) flags.add('RTL 候補のみ')
        }
        if (!approvedNA && req.requiredRelations.includes('verified_by') && !direct.some(t => approved(t) && t.relation === 'verified_by'))
          flags.add(candidatePatternLink(direct) ? 'パターン候補のみ' : 'パターン未リンク')
        const text = [req.id, req.title, req.statement, ac.id, ac.expected, ob?.id, ob?.condition,
          ob?.viewpoint, ob?.reason, ...flags, ...details].join(' ').toLowerCase()
        const values=measured.get(req.id)||[]
        rows.push({req, ac, ob, applicable, counts, cps, observations, executionEvidence, implementation, details, flags, text,
          measuredCoverage:{count:values.length,items:values.slice(0,5)}})
      }
    }
  }
  return {rows, requirements}
}


// This closure runs on the graph worker. Only the requested page crosses
// the thread boundary, with the request ID to discard superseded filters.
export function matrixQuery(records,profile){
  let summary,rows,filtered,lastKey
  return ({term='',flag='',flags='',match='all',order='source',start=0,size=100,ticket})=>{
    term=term.trim().toLowerCase()
    if(!summary){
      const data=inspect(records,profile)
      rows=data.rows
      const n=rows.filter(row=>row.ob).length
      const a=rows.filter(row=>row.applicable).length
      const linked=rows.filter(r=>r.applicable&&r.cps.length&&!r.flags.has('パターン未リンク') && !r.flags.has('パターン候補のみ')).length
      const rtl=rows.filter(r=>r.applicable&&r.counts.has('rtl')).length
      const na=rows.filter(row=>row.ob?.naApproved===true).length
      const undecided=n-a-na
      summary={requirements:data.requirements.length,n,a,na,undecided,linked,rtl,missing:rows.length-n}
      records=null
    }
    const selected=[...new Set([...(flag?[flag]:[]),...(flags?flags.split('|'):[])])].sort()
    const key=JSON.stringify([term,selected,match,order])
    if(key!==lastKey){
      filtered=rows.filter(row=>(!selected.length||(match==='any'?selected.some(f=>row.flags.has(f)):
        selected.every(f=>row.flags.has(f))))&&row.text.includes(term))
      if(order==='requirement'||order==='gaps'){
        const compare=(a,b)=>a<b?-1:a>b?1:0
        filtered.sort((a,b)=>(order==='gaps'?b.flags.size-a.flags.size:0)||compare(a.req.id,b.req.id))
      }
      lastKey=key
    }
    return {summary,ticket,start,total:filtered.length,items:filtered.slice(start,start+size)}
  }
}
