// Evaluate each checkpoint separately. Historical and synthetic runs remain visible.
export function checkpointState(runs) {
  const current = runs.filter(run => run.freshness === 'current' && run.provenance !== 'synthetic')
  const evaluated = current.filter(run => run.artifactValid === true && ['pass', 'fail'].includes(run.status))
  if (evaluated.some(run => run.status === 'fail')) return 'FAIL'
  if (current.length === 1 && evaluated.length === 1) return 'PASS'
  if (!current.length || current.every(run => run.status === 'not_run')) return '未実施'
  return '未判定'
}

export function implementationState(links) {
  if (!links.length) return '未リンク'
  const states = new Set(links.map(link => {
    if (link.state === 'confirmed') return '関連承認済み'
    if (link.reviewState === 'stale') return '変更後要レビュー'
    if (link.state === 'unresolved') return '範囲未解決（欠損）'
    if (link.state === 'candidate') return '候補'
    return '未確認'
  }))
  return ['関連承認済み', '変更後要レビュー', '範囲未解決（欠損）', '候補', '未確認']
    .filter(label => states.has(label)).join(' / ')
}
