// Presents Core address-space judgements; never recomputes overlap or hits.
function target(kind, anchor) {
  return anchor ? { kind, anchor } : { kind, missing: true, label: '根拠なし' }
}

export function evidenceTargets(evidence) {
  return {
    decodeRtl: target('decodeRtl', evidence && evidence.decodeAnchor),
    errorSpec: target('errorSpec', evidence && evidence.errorSpecAnchor)
  }
}

export function isCurrent(result, current) {
  return !!result && result.snapshot === current.snapshot && result.profile === current.profile
}

export function regionRows(analysis, current) {
  const stale = !isCurrent(analysis, current)
  return analysis.regions.map(r => ({
    id: r.id, status: r.status, reason: r.reason, stale, ...evidenceTargets(r)
  }))
}

export function overlapRows(analysis, current) {
  const stale = !isCurrent(analysis, current)
  return analysis.overlaps.map(o => ({
    regions: o.regions, kind: o.kind, decodeWinner: o.decodeWinner, stale,
    targets: o.evidence.map(evidenceTargets)
  }))
}

export function accessRow(result, current) {
  const stale = !isCurrent(result, current)
  return {
    result: stale ? 'stale' : result.result,
    reason: stale ? 'snapshot/profile changed' : result.reason,
    regions: result.regions, targets: result.evidence.map(evidenceTargets)
  }
}

export function selectRow(row, kind, selection) {
  const t = (row.targets ? row.targets[0] : row)[kind]
  if (!t || t.missing) return { ...selection, missing: kind }
  return { ...selection, missing: null, anchor: t.anchor, kind: t.kind }
}
