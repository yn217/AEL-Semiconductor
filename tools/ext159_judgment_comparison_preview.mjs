// EXT-159 candidate display model. Existing comparison owns verdict semantics.
import {compareJudgments, judgmentScopeKey, conclusionLabel} from '../viewer/features/ai-review/ai-judgment-compare.mjs'

export function judgmentComparisonPreview(results) {
  const buckets = new Map()
  results.forEach((result, index) => {
    const key = judgmentScopeKey(result, index)
    if (!buckets.has(key)) buckets.set(key, [])
    buckets.get(key).push(result)
  })
  return [...buckets].map(([key, entries]) => {
    const first = entries[0] || {}
    const ids = entries.map(r => r?.modelId)
    const invalid = key.startsWith('invalid:') || ids.some(id => typeof id !== 'string' || !id.trim()) ||
      new Set(ids).size !== ids.length
    const comparison = invalid ? null : compareJudgments(entries).groups[0]
    const conclusion = comparison?.conclusion ?? 'unknown'
    return {
      scope: Object.fromEntries(['snapshotId','profileId','requirementId','targetId','inputDigest','instanceId']
        .map(field => [field, first[field] ?? null])),
      models: ids, conclusion, label: conclusionLabel[conclusion],
      evidence: comparison?.evidence ?? [], unlocated: comparison?.unlocated ?? null,
      reasons: invalid ? ['比較範囲またはモデル識別子が不明・重複'] : [],
      approval: 'unreviewed'
    }
  })
}
