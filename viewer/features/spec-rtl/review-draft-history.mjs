export function createReviewDraftHistory(limit = 100) {
  const entries = new Map()
  const copy = value => ({action:value.action, reason:value.reason, correctionOf:value.correctionOf ?? null})
  return {
    seed(id, value) { if (!entries.has(id)) entries.set(id, {past:[], current:copy(value), future:[]}) },
    push(id, value) {
      const entry = entries.get(id)
      if (!entry) return
      const next = copy(value)
      if (JSON.stringify(next) === JSON.stringify(entry.current)) return
      entry.past.push(entry.current)
      if (entry.past.length > limit) entry.past.shift()
      entry.current = next
      entry.future = []
    },
    move(id, direction) {
      const entry = entries.get(id)
      if (!entry) return null
      const from = direction === 'undo' ? entry.past : entry.future
      const to = direction === 'undo' ? entry.future : entry.past
      if (!from.length) return null
      to.push(entry.current)
      entry.current = from.pop()
      return copy(entry.current)
    },
    available(id) { const e = entries.get(id); return {undo:!!e?.past.length, redo:!!e?.future.length} },
    remove(id) { entries.delete(id) },
    clear() { entries.clear() }
  }
}
