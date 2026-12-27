// Reverse lookup for explicit anchors in the Core's performance view payload.
// The caller must supply the current, scope-checked view.
export function performanceItemsForAnchor(view, anchor) {
  if (!view || typeof anchor !== 'string' || !anchor) return []
  const matches = []
  const add = (kind, id, item) => {
    if (Array.isArray(item.anchorRefs) && item.anchorRefs.includes(anchor)) matches.push({kind, id})
  }
  for (const row of view.budgets || [])
    add('budget', row.measurementId ? row.budgetId + '/' + row.measurementId : row.budgetId, row)
  for (const row of view.timeline?.items || []) add('transaction', row.id, row)
  for (const row of view.stallCandidates || []) add('stall', row.resource, row)
  return matches
}
