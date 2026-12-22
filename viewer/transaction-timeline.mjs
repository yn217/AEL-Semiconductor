// Transaction timeline layout model (docs/74 6.2). Pure data in, view model out.
// Order verdicts come from Core (docs/51, 64); this module never derives them.
const LANE_ORIGIN = {expected: '期待', observed: '実測', solver_candidate: 'solver由来'}
const ORIGINS = Object.keys(LANE_ORIGIN)
const MARKER_KINDS = new Set(['request', 'accept', 'response', 'complete', 'start', 'retry', 'abort', 'reset'])
const TERMINAL = new Set(['abort', 'reset'])

export const laneOriginLabel = origin => LANE_ORIGIN[origin] || '不明'

// Local edges of different domains are never compared.
export function chooseAxis(events, requested = 'time') {
  const domains = new Set(events.map(e => e.domainRef ?? ''))
  if (requested === 'cycle') {
    if (domains.size > 1) return {mode: 'time', reason: 'multi-domain-cycle-refused'}
    return {mode: 'cycle', reason: null}
  }
  return {mode: 'time', reason: null}
}

function position(event, mode) {
  const v = mode === 'cycle' ? event.localEdge : event.absoluteTime
  return Number.isInteger(v) ? v : null
}

function classify(list, coverage, mode) {
  const kinds = new Set(list.map(e => e.eventKind))
  if (kinds.has('reset')) return 'reset_interrupted'
  if (kinds.has('abort')) return 'aborted'
  if (kinds.has('response')) return 'responded'
  if (kinds.has('complete')) return 'completed_no_response_record'
  const last = Math.max(...list.map(e => position(e, mode)))
  const covered = coverage && coverage.some(c => c.start <= last && c.end > last)
  return covered ? 'no_response' : 'open_end'
}

// A dump gap is never drawn as a continuous line.
function splitAtGaps(start, end, gaps) {
  let parts = [[start, end]]
  for (const g of gaps) {
    parts = parts.flatMap(([s, e]) => {
      if (g.end <= s || g.start >= e) return [[s, e]]
      const out = []
      if (g.start > s) out.push([s, g.start])
      if (g.end < e) out.push([g.end, e])
      return out
    })
  }
  return parts
}

export function buildTimeline(events, {axis = 'time', gaps = [], coverage = null, collapsed = new Set(), verdicts = new Map()} = {}) {
  const {mode, reason} = chooseAxis(events, axis)
  const unplaced = []
  const tree = new Map()
  for (const e of events) {
    if (position(e, mode) === null) { unplaced.push(e.id); continue }
    const inst = e.instanceRef ?? 'unknown', channel = e.channelRef ?? 'unknown', tx = e.transactionRef ?? 'unknown'
    const origin = ORIGINS.includes(e.origin) ? e.origin : 'unknown'
    let node = tree
    for (const p of [inst, channel, tx]) {
      if (!node.has(p)) node.set(p, new Map())
      node = node.get(p)
    }
    if (!node.has(origin)) node.set(origin, [])
    node.get(origin).push(e)
  }
  const lanes = []
  const observedKeys = new Set(), expectedLanes = []
  for (const [inst, chans] of tree) {
    lanes.push({kind: 'instance', id: inst, depth: 0})
    for (const [chan, txs] of chans) for (const [tx, origins] of txs) {
      if (origins.has('observed')) observedKeys.add(inst + '/' + chan + '/' + tx)
    }
    if (collapsed.has(inst)) continue
    for (const [chan, txs] of chans) {
      const chanId = inst + '/' + chan
      lanes.push({kind: 'channel', id: chanId, depth: 1})
      if (collapsed.has(chanId)) continue
      for (const [tx, origins] of txs) {
        for (const [origin, list] of origins) {
          list.sort((a, b) => position(a, mode) - position(b, mode))
          const items = []
          for (const e of list) {
            const at = position(e, mode)
            if (e.eventKind === 'stall') {
              const end = Number.isInteger(e.endAt) ? e.endAt : at
              for (const [s, t] of splitAtGaps(at, end, gaps)) items.push({type: 'span', pattern: 'stall', start: s, end: t, eventId: e.id})
            } else if (MARKER_KINDS.has(e.eventKind)) {
              items.push({type: 'marker', kind: e.eventKind, at, eventId: e.id})
            }
          }
          const accept = list.find(e => e.eventKind === 'accept' || e.eventKind === 'start')
          const done = list.find(e => e.eventKind === 'complete' || TERMINAL.has(e.eventKind))
          if (accept) {
            const s = position(accept, mode)
            const openEnd = !done
            const stop = openEnd ? Math.max(...list.map(e => position(e, mode))) : position(done, mode)
            const parts = splitAtGaps(s, stop, gaps)
            parts.forEach(([a, b], i) => items.push({type: 'span', pattern: 'active', start: a, end: b, openEnd: openEnd && i === parts.length - 1, eventId: accept.id}))
          }
          const lane = {kind: 'transaction', id: chanId + '/' + tx + '/' + origin, depth: 2, origin, originLabel: laneOriginLabel(origin),
            transactionRef: tx, status: classify(list, origin === 'observed' ? coverage : null, mode), items,
            firstEventId: list[0].id, verdict: verdicts.get(tx) ?? {result: 'unknown', source: null}}
          lanes.push(lane)
          if (origin === 'expected') expectedLanes.push({tx, key: chanId + '/' + tx})
        }
      }
    }
  }
  const unobserved = expectedLanes.filter(l => !observedKeys.has(l.key)).map(l => l.tx)
  return {axis: mode, axisNote: reason, lanes, unplaced, unobserved}
}

export function visibleRange(events, [from, to], mode = 'time') {
  return events.filter(e => {
    const at = position(e, mode)
    if (at === null) return false
    const end = Number.isInteger(e.endAt) ? e.endAt : at
    return end >= from && at <= to
  })
}

// Request only what is visible and not already fetched for this snapshot.
export function missingRanges(wanted, have) {
  let gaps = [wanted]
  for (const h of have) {
    gaps = gaps.flatMap(([s, e]) => {
      if (h[1] < s || h[0] > e) return [[s, e]]
      const out = []
      if (h[0] > s) out.push([s, h[0] - 1])
      if (h[1] < e) out.push([h[1] + 1, e])
      return out
    })
  }
  return gaps
}

export function zoom(view, factor, center) {
  const [s, e] = view
  const span = Math.max(1, Math.round((e - s) / factor))
  const c = Number.isInteger(center) ? center : Math.round((s + e) / 2)
  const ratio = e === s ? 0.5 : (c - s) / (e - s)
  const start = Math.round(c - span * ratio)
  return [start, start + span]
}

export const pan = (view, delta) => [view[0] + delta, view[1] + delta]

export function selectRange(a, b) {
  if (!Number.isInteger(a) || !Number.isInteger(b)) return null
  return a <= b ? [a, b] : [b, a]
}

export function toggleCollapse(collapsed, laneId) {
  const next = new Set(collapsed)
  if (next.has(laneId)) next.delete(laneId)
  else next.add(laneId)
  return next
}

export function searchId(events, query) {
  const q = String(query ?? '').trim()
  if (!q) return []
  return events.filter(e => e.id === q || e.transactionRef === q).map(e => e.id)
}

// Targets come only from recorded refs; absent refs stay disabled.
export function navigationTargets(event) {
  const l = event?.links ?? {}
  return ['spec', 'rtl', 'pattern', 'wave'].map(kind => ({kind, ref: l[kind] ?? null, enabled: !!l[kind]}))
}

export function verdictLabel(v) {
  switch (v?.result) {
    case 'pass': return '順序OK'
    case 'fail': return '順序違反'
    case 'legal_reorder': return '異ID合法逆順'
    case 'not_applicable': return '対象外'
    default: return '未判定'
  }
}

export function stateBanner(status, hasPrevious) {
  if (status === 'error' || status === 'stale') return {status, keepPrevious: hasPrevious, retry: true}
  return {status, keepPrevious: false, retry: false}
}
