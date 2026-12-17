// Keep user ordering and per-range roles as selections change.
export function reconcileRanges(previous, selected, spans) {
  const keys = [...new Set([...selected.map(value=>'anchor:'+value), ...spans.map(value=>'span:'+value)])]
  const wanted = new Set(keys)
  const kept = previous.filter(item=>wanted.has(item.key))
  const existing = new Set(kept.map(item=>item.key))
  return [...kept, ...keys.filter(key=>!existing.has(key)).map(key=>({key, role:null}))]
}
