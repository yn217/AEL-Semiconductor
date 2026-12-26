// Workbench view model for AI verification generation (docs/81 §7.4).
// Missing facts stay 'unknown'; nothing is inferred or defaulted.
export const UNKNOWN = 'unknown'
const FAILED = new Set(['blocked', 'failed', 'needs_input'])
const present = v => Array.isArray(v) ? v.length > 0 : v !== undefined && v !== null && v !== ''
const show = v => present(v) ? (Array.isArray(v) ? v.join(', ') : String(v)) : UNKNOWN

export function keyOf(k) {
  if (!k || !present(k.obligationId) || !present(k.profileId) || !present(k.viewpointVersion)) return null
  return [k.obligationId, k.profileId, k.caseId ?? '', k.expectationId ?? '', k.viewpointVersion].join('|')
}

// Reason a result cannot count as processed, or null when it is a valid candidate.
function rejection(c, ctx) {
  if (c.snapshotId !== ctx.snapshotId) return ['stale', 'snapshot mismatch']
  if (FAILED.has(c.status)) return [c.status, c.reason || UNKNOWN]
  if (!present(c.stimulus)) return ['queued', 'stimulus missing']
  if (!['approved_spec', 'derived_candidate', 'TBD'].includes(c.expectedOrigin)) return ['incomplete', 'expectedOrigin unknown']
  if (c.expectedOrigin === 'TBD') return ['needs_input', 'expectation TBD']
  if (!present(c.expected) && c.expectedOrigin !== 'TBD') return ['incomplete', 'expected missing']
  if (!present(c.observables)) return ['incomplete', 'observables missing']
  if (!present(c.sourceAnchorRefs)) return ['incomplete', 'evidence missing']
  return null
}

export function buildRows(targets, results, ctx) {
  const byKey = new Map()
  for (const r of results || []) {
    const k = keyOf(r.targetKey)
    if (k) byKey.set(k, r)
  }
  return (targets || []).map(t => {
    const key = keyOf(t.targetKey)
    const c = key && byKey.get(key)
    const row = {key, viewpoint: show(t.viewpoint), specAnchors: t.specAnchors || [], spec: show(t.specText),
      preconditions: UNKNOWN, stimulus: UNKNOWN, expected: UNKNOWN, timing: UNKNOWN, observables: UNKNOWN,
      evidence: UNKNOWN, duplicate: UNKNOWN, reason: '', refutation: UNKNOWN, state: 'queued', processed: false}
    if (!key) return {...row, state: 'needs_input', reason: 'targetKey incomplete'}
    if (t.targetKey.viewpointVersion !== ctx.viewpointVersion || t.targetKey.profileId !== ctx.profileId)
      return {...row, state: 'stale', reason: 'profile or viewpoint version mismatch'}
    if (!c) return {...row, state: t.state && t.state !== 'generatable' ? t.state : 'queued',
      reason: t.reason || 'no response'}
    const bad = rejection(c, ctx)
    Object.assign(row, {
      preconditions: show(c.preconditions), stimulus: show(c.stimulus), timing: show(c.timing),
      expected: c.expectedOrigin === 'TBD' ? 'TBD' : show(c.expected), observables: show(c.observables),
      evidence: show(c.sourceAnchorRefs), duplicate: show(c.duplicateOf), refutation: show(c.refutation)})
    if (bad) return {...row, state: bad[0], reason: bad[1]}
    if (!present(c.refutation)) return {...row, state: 'review_pending', reason: 'refutation missing'}
    return {...row, state: 'processed', processed: true}
  })
}

export function applyFilter(rows, f = {}) {
  return rows.filter(r => (!f.state || r.state === f.state) && (!f.viewpoint || r.viewpoint === f.viewpoint))
}

// Moves to the next unprocessed row within the filter; selection/filter are untouched when none remains.
export function nextUnprocessed(rows, state) {
  const list = applyFilter(rows, state.filter)
  const at = list.findIndex(r => r.key === state.selected)
  for (let i = at + 1; i < list.length; i++)
    if (!list[i].processed) return {...state, selected: list[i].key, boundary: false}
  return {...state, boundary: true}
}

const esc = s => String(s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]))
const COLS = ['viewpoint', 'preconditions', 'stimulus', 'expected', 'timing', 'observables', 'evidence', 'duplicate', 'reason']

// Wires list selection, filter and "next unprocessed" to the DOM; every operation is appended to root.__log.
export function mountGenerationView(root, rows, init = {}) {
  const {onSource, onSelect, ...initial} = init
  let state = {filter: {}, selected: null, boundary: false, ...initial}
  const log = root.__log = []
  const viewpoints = [...new Set(rows.map(r => r.viewpoint))]
  const draw = () => {
    const controls = '<div data-zone="controls">' +
      viewpoints.map(v => `<button data-action="filter" data-viewpoint="${esc(v)}">${esc(v)}</button>`).join('') +
      '<button data-action="clear-filter">all</button><button data-action="next">next unprocessed</button></div>'
    root.innerHTML = controls + renderHtml(rows, state)
    root.dataset.selected = state.selected ?? ''
    root.dataset.filter = state.filter.viewpoint ?? ''
    root.dataset.boundary = String(!!state.boundary)
  }
  root.addEventListener('click', e => {
    const el = e.target.closest ? e.target.closest('[data-action],tr[data-key]') : null
    if (!el) return
    const a = el.dataset.action
    if (a === 'source') {
      if (typeof onSource === 'function') onSource(el.dataset.anchor, state.selected)
      return
    }
    if (a === 'next') state = nextUnprocessed(rows, state)
    else if (a === 'filter') state = {...state, filter: {...state.filter, viewpoint: el.dataset.viewpoint}, boundary: false}
    else if (a === 'clear-filter') state = {...state, filter: {}, boundary: false}
    else if (el.dataset.key) state = {...state, selected: el.dataset.key, boundary: false}
    else return
    log.push({op: a || 'select', selected: state.selected, filter: state.filter, boundary: !!state.boundary})
    if (typeof onSelect === 'function' && state.selected) onSelect(state.selected)
    draw()
  })
  draw()
  return () => state
}

export function renderHtml(rows, state) {
  const list = applyFilter(rows, state.filter)
  const sel = rows.find(r => r.key === state.selected)
  const head = COLS.map(c => `<th>${c}</th>`).join('')
  const body = list.map(r => `<tr data-key="${esc(r.key)}" data-state="${r.state}"${r.key === state.selected ? ' aria-selected="true"' : ''}>` +
    COLS.map(c => `<td data-col="${c}">${esc(r[c])}</td>`).join('') + '</tr>').join('')
  const anchors = (sel?.specAnchors || []).map(a =>
    `<button data-action="source" data-anchor="${esc(a)}">${esc(a)}</button>`).join('')
  const details = sel ? ['preconditions','stimulus','expected','timing','observables','evidence','duplicate','reason']
    .map(k=>`<dt>${esc(k)}</dt><dd>${esc(sel[k] ?? UNKNOWN)}</dd>`).join('') : ''
  return `<table data-zone="list"><tr>${head}</tr>${body}</table>` +
    `<div data-generation-compare style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(24rem,100%),1fr));gap:1rem"> ` +
    `<section data-zone="spec"><h3>仕様</h3>${sel ? esc(sel.spec) : ''}${anchors}</section>` +
    `<section data-zone="pattern"><h3>生成パタン</h3><dl>${details}</dl></section></div>` +
    `<section data-zone="refutation"><h3>独立レビュー</h3>${sel ? esc(sel.refutation) : ''}</section>`
}
