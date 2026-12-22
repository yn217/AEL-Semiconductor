// Render helpers for the Core-provided arbitration contract; no rule logic lives here.
export function formatPointerUpdate(contract) {
  const u = contract && contract.pointerUpdate
  return u ? `${u.formula} @${u.event} (${u.anchor})` : '未判定'
}

export function timelineRows(timeline) {
  const stale = timeline.status === 'stale'
  return timeline.events.map(e => ({
    cycle: e.cycle, kind: e.kind, requester: e.requester ?? '-',
    pointer: e.pointerPre === e.pointerPost ? String(e.pointerPost) : `${e.pointerPre} -> ${e.pointerPost}`,
    stale,
  }))
}
