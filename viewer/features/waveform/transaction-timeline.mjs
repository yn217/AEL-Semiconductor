// Transaction timeline layout model (docs/74 6.2). Pure data in, view model out.
// Order verdicts come from Core (docs/51, 64); this module never derives them.
const LANE_ORIGIN = {expected: '期待', observed: '実測', solver_candidate: 'solver由来'}
const ORIGINS = Object.keys(LANE_ORIGIN)
const MARKER_KINDS = new Set(['request', 'accept', 'response', 'complete', 'start', 'retry', 'abort', 'reset'])
const MARKERS = {request:'○', accept:'◆', start:'▶', complete:'■', response:'●', retry:'↻', abort:'×', reset:'↺'}
const TERMINAL = new Set(['abort', 'reset'])

export const laneOriginLabel = origin => LANE_ORIGIN[origin] || '不明'

// Local edges of different domains are never compared.
export function chooseAxis(events, requested = 'time') {
  const domains = new Set(events.map(e => e.domainRef ?? ''))
  if (requested === 'cycle') {
    if (domains.size > 1) return {mode: 'time', reason: 'multi-domain-cycle-refused'}
    if (new Set(events.map(e=>e.instanceRef??'')).size > 1)
      return {mode:'time',reason:'multi-instance-cycle-refused'}
    return {mode: 'cycle', reason: null}
  }
  return {mode: 'time', reason: null}
}

function position(event, mode) {
  const v = mode === 'cycle' ? event.localEdge : event.absoluteTime
  return Number.isSafeInteger(v) ? v : null
}

function orderedEvents(events,axis){
  const mode=chooseAxis(events,axis).mode
  return events.filter(e=>position(e,mode)!==null)
    .sort((a,b)=>position(a,mode)-position(b,mode)||String(a.id).localeCompare(String(b.id)))
}

// Navigation is limited to the fetched event set and never invents a timestamp.
export function adjacentEvent(events, selected, direction, axis='time') {
  const ordered=orderedEvents(events,axis)
  const index=ordered.findIndex(e=>e.id===selected)
  if(index<0)return direction>0?ordered[0]?.id??null:ordered.at(-1)?.id??null
  return ordered[index+direction]?.id??null
}

// Normalize once per viewport and skip irrelevant gaps with binary search.
function indexGaps(gaps) {
  const sorted = gaps.filter(g => Number.isFinite(g.start) && Number.isFinite(g.end) && g.end > g.start)
    .map(g => ({start:g.start, end:g.end})).sort((a,b) => a.start-b.start)
  const merged = []
  for (const gap of sorted) {
    const last = merged.at(-1)
    if (last && gap.start <= last.end) last.end = Math.max(last.end, gap.end)
    else merged.push(gap)
  }
  return merged
}

function firstGapAfter(gaps, at) {
  let lo = 0, hi = gaps.length
  while (lo < hi) {
    const mid = lo + Math.floor((hi-lo)/2)
    if (gaps[mid].end <= at) lo = mid+1
    else hi = mid
  }
  return lo
}

function classify(list, coverage, mode, gaps) {
  // A reset after a completed transaction does not interrupt that transaction.
  let active = false, status = null
  for (const event of list) {
    const kind = event.eventKind
    if (kind === 'accept' || kind === 'start') { active = true; status = null }
    else if (kind === 'response') { active = false; status = 'responded' }
    else if (kind === 'complete') { active = false; status = 'completed_no_response_record' }
    else if (kind === 'reset' && active) { active = false; status = 'reset_interrupted' }
    else if (kind === 'abort' && active) { active = false; status = 'aborted' }
  }
  if (status) return status
  const last = position(list.at(-1), mode)
  const nextGap = gaps[firstGapAfter(gaps, last)]
  const covered = active && coverage && coverage.some(c => c.start <= last && c.end > last &&
    (!nextGap || nextGap.start >= c.end))
  return covered ? 'no_response' : 'open_end'
}

// A dump gap is never drawn as a continuous line.
function splitAtGaps(start, end, gaps) {
  const parts = []
  let cursor = start
  for (let i = firstGapAfter(gaps, start); i < gaps.length && gaps[i].start < end; i++) {
    const gap = gaps[i]
    if (gap.start > cursor) parts.push([cursor, gap.start])
    cursor = Math.max(cursor, gap.end)
    if (cursor >= end) return parts
  }
  if (cursor < end || (cursor === end && start === end)) parts.push([cursor, end])
  return parts
}

export function buildTimeline(events, {axis = 'time', gaps = [], coverage = null, collapsed = new Set(), verdicts = new Map()} = {}) {
  const {mode, reason} = chooseAxis(events, axis)
  const gapIndex = indexGaps(gaps)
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
        for (const [origin, originEvents] of origins) {
          const domains=new Map()
          for(const event of originEvents){
            const domain=event.domainRef??'unknown'
            if(!domains.has(domain))domains.set(domain,[])
            domains.get(domain).push(event)
          }
          for(const [domain,list] of domains){
          list.sort((a, b) => position(a, mode) - position(b, mode))
          const items = []
          for (const e of list) {
            const at = position(e, mode)
            if (e.eventKind === 'stall') {
              const end = Number.isInteger(e.endAt) ? e.endAt : at
              for (const [s, t] of splitAtGaps(at, end, gapIndex)) items.push({type: 'span', pattern: 'stall', start: s, end: t, eventId: e.id})
            } else if (MARKER_KINDS.has(e.eventKind)) {
              items.push({type: 'marker', kind: e.eventKind, at, eventId: e.id})
            }
          }
          let accept = null
          const span = (end, openEnd, endRef=null) => {
            const parts = splitAtGaps(position(accept, mode), end, gapIndex)
            parts.forEach(([a, b], i) => items.push({type: 'span', pattern: 'active', start: a, end: b,
              openEnd: openEnd && i === parts.length - 1, eventId: accept.id, startRef:accept.id, endRef}))
          }
          for (const event of list) {
            if (!accept && (event.eventKind === 'accept' || event.eventKind === 'start')) accept = event
            else if (accept && ['complete', 'response', 'abort', 'reset'].includes(event.eventKind)) {
              span(position(event, mode), false, event.id); accept = null
            }
          }
          if (accept) span(position(list.at(-1), mode), true)
          const lane = {kind: 'transaction', id: chanId + '/' + tx + '/' + origin + (domains.size>1?'/'+domain:''), depth: 2,
            origin, domainRef:domain, originLabel: laneOriginLabel(origin),
            transactionRef: tx, status: classify(list, origin === 'observed' ? coverage : null, mode, gapIndex), items,
            firstEventId: list[0].id, verdict: verdicts.get(tx) ?? {result: 'unknown', source: null}}
          lanes.push(lane)
          if (origin === 'expected') expectedLanes.push({tx, key: chanId + '/' + tx})
          }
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

// ---- API response handling and DOM (docs/74 6.2). Verdicts and ordering are never derived here.
const VERDICTS = new Set(['pass', 'fail', 'legal_reorder', 'not_applicable', 'unknown'])
const STATUS_LABEL = {
  responded: '応答あり', completed_no_response_record: '完了(応答記録なし)', no_response: '応答なし',
  open_end: '実行中(終端未観測)', aborted: '中断', reset_interrupted: 'reset中断'}

export function acceptTimelineResponse(result, snapshot, axis, profile) {
  if (!result || typeof result !== 'object' || !Array.isArray(result.events) || !Array.isArray(result.gaps) ||
      !Array.isArray(result.coverage) || !Array.isArray(result.unplaced) || !Array.isArray(result.excluded)) return {ok: false, reason: 'invalid'}
  if (result.snapshotId !== snapshot) return {ok: false, reason: 'snapshot-mismatch'}
  if (profile != null && result.profileId !== profile) return {ok: false, reason: 'profile-mismatch'}
  if (result.axis !== axis) return {ok: false, reason: 'axis-mismatch'}
  return {ok: true}
}

// absoluteTime is {tick, unit, base} in the API; the server has already refused mixed unit/base.
export function viewEvents(events) {
  return events.map(e => ({...e, absoluteTime: Number.isSafeInteger(e.absoluteTime?.tick) ? e.absoluteTime.tick : null}))
}

export function acceptVerdicts(raw) {
  const out = new Map()
  for (const [tx, v] of Object.entries(raw && typeof raw === 'object' ? raw : {})) {
    if (v && VERDICTS.has(v.result) && typeof v.source === 'string' && v.source) out.set(tx, {result: v.result, source: v.source})
  }
  return out
}

export function filterEvents(events, text) {
  const q = String(text ?? '').trim()
  if (!q) return events
  return events.filter(e => [e.transactionRef, e.instanceRef, e.channelRef].some(v => typeof v === 'string' && v.includes(q)))
}

export function mergeWindow(cache, response) {
  const events = new Map(cache.events)
  for (const e of response.events) events.set(e.id, e)
  const keep = (list, add) => {
    const seen = new Set(list.map(x => x.id + ':' + x.start + ':' + x.end))
    return list.concat(add.filter(x => !seen.has(x.id + ':' + x.start + ':' + x.end)))
  }
  return {events, have: cache.have.concat([response.range]), gaps: keep(cache.gaps, response.gaps), coverage: keep(cache.coverage, response.coverage)}
}

const pct = (x, [a, b]) => Math.max(0, Math.min(100, (x - a) / Math.max(1, b - a) * 100))

function node(doc, tag, attrs = {}, text = '') {
  const el = doc.createElement(tag)
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v)
  if (text) el.textContent = text
  return el
}

export function renderTimeline(doc, host, model, {view, selected = null, verdictOf = () => null, onSelect, onCollapse}) {
  host.replaceChildren()
  const place = (el, a, b) => {
    const left = pct(a, view), right = pct(b, view)
    el.style.cssText = `position:absolute;top:2px;height:16px;left:${left}%;width:${Math.max(0.4, right - left)}%;padding:0;`
  }
  for (const lane of model.lanes) {
    const row = node(doc, 'div', {'data-lane-kind': lane.kind, 'data-lane-id': lane.id})
    row.style.cssText = `display:flex;align-items:center;padding-left:${lane.depth * 12}px;min-height:22px`
    if (lane.kind !== 'transaction') {
      const toggle = node(doc, 'button', {'data-collapse': lane.id, type: 'button'}, lane.id.split('/').pop())
      toggle.onclick = () => onCollapse(lane.id)
      row.append(toggle)
      host.append(row)
      continue
    }
    row.dataset.laneOrigin = lane.origin
    row.dataset.status = lane.status
    const verdict = lane.verdict
    row.dataset.verdict = verdict.result
    const label = node(doc, 'span', {}, `${lane.transactionRef} [${lane.originLabel} · ${lane.domainRef}] ${STATUS_LABEL[lane.status] || lane.status} ${verdictLabel(verdict)}${verdict.source ? ' (' + verdict.source + ')' : ''}`)
    label.style.cssText = 'flex:0 0 22em;font-size:12px'
    const track = node(doc, 'div', {'data-track': lane.id})
    track.style.cssText = 'position:relative;flex:1;height:20px;border-bottom:1px solid currentColor'
    for (const item of lane.items) {
      const kind = item.type === 'marker' ? 'marker' : item.pattern
      const description = `${item.kind || item.pattern} · ${item.eventId}`
      const el = node(doc, 'button', {type: 'button', 'data-event-id': item.eventId, 'data-item': item.type, 'data-kind': item.kind || item.pattern,
        'aria-pressed': String(selected === item.eventId), 'aria-label': description, title: description})
      if (item.type === 'marker') {
        if (item.at < view[0] || item.at > view[1]) continue
        place(el, item.at, item.at)
        el.style.width = '8px'
        el.style.zIndex = '2'
        el.textContent = MARKERS[item.kind] || '?'
      } else {
        if (item.end < view[0] || item.start > view[1]) continue
        place(el, item.start, item.end)
        el.dataset.start = item.start
        el.dataset.end = item.end
        if (item.openEnd) el.dataset.openEnd = 'true'
        el.style.opacity = '0.7'
        el.style.background = kind === 'stall'
          ? 'repeating-linear-gradient(45deg,currentColor 0 3px,transparent 3px 6px)' : 'currentColor'
      }
      el.onclick = () => onSelect(item.eventId)
      track.append(el)
    }
    row.append(label, track)
    host.append(row)
  }
}

export function setupTransactionTimeline(button, {request, snapshot, currentSnapshot = () => snapshot.snapshotId,
  currentProfile = () => snapshot.profileId, jump = () => {}, initialSpan = 1024,
  getSelection=()=>null,onSelection=()=>{}}) {
  const dialog = document.getElementById('transaction-timeline')
  dialog.innerHTML = '<header><strong>Transactionタイムライン (候補)</strong><button data-close type="button">閉じる</button></header>' +
    '<div data-tt-top><span data-tt-run></span> <span data-tt-profile></span> ' +
    '<label>filter <input data-tt-filter></label> <label>軸 <select data-tt-axis><option value="time">共通時刻</option><option value="cycle">cycle</option></select></label> ' +
    '<button data-tt-zoom-in type="button">拡大</button><button data-tt-zoom-out type="button">縮小</button>' +
    '<button data-tt-pan-left type="button">←</button><button data-tt-pan-right type="button">→</button> ' +
    '<label>ID検索 <input data-tt-search maxlength="128"></label><button data-tt-search-go type="button">検索</button> <button data-tt-reload type="button">再読込</button></div>' +
    '<div data-tt-search-results role="status"></div>' +
    '<p role="status" data-tt-status></p><p data-tt-range></p><p data-tt-cursor></p><div data-tt-ruler></div>' +
    '<div data-tt-gaps></div><div data-tt-lanes></div><p data-tt-unobserved></p>'+
    '<nav><button data-tt-prev>前のイベント</button> <button data-tt-next>次のイベント</button> <small>取得済み範囲</small></nav><div data-tt-nav></div>'
  const returnButton=document.createElement('button')
  returnButton.type='button';returnButton.hidden=true
  returnButton.textContent='タイムラインの選択へ戻る'
  returnButton.style.cssText='position:fixed;bottom:20px;right:20px;z-index:20'
  document.body.append(returnButton)
  returnButton.onclick=()=>{returnButton.hidden=true;button.click()}
  const q = s => dialog.querySelector(s)
  q('[data-tt-ruler]').style.cssText='min-height:18px;flex-shrink:0;cursor:crosshair;border-bottom:1px solid currentColor'
  const log = []
  dialog.dataset.ttLog = '[]'
  const record = e => {
    log.push(e)
    if(log.length>200)log.shift()
    dialog.dataset.ttLog = JSON.stringify(log)
  }
  const state = {axis: 'time', view: null, userView: false, collapsed: new Set(), filter: '', selected: null, cursor: null, selection: null,
    cache: {events: new Map(), have: [], gaps: [], coverage: [], verdicts: new Map(), profileId: '', extent: null}, token: 0, unplaced: new Set()}
  const resetCache = () => { state.cache = {events: new Map(), have: [], gaps: [], coverage: [], verdicts: new Map(), profileId: '', extent: null}; state.unplaced = new Set() }
  let eventOrder={source:null}
  let pendingRead=null, pendingSearch=null
  let scope=JSON.stringify([currentSnapshot(),currentProfile()])
  function cancelRead(){
    state.token++
    pendingRead?.abort()
    pendingRead=null
  }
  function syncScope(){
    const next=JSON.stringify([currentSnapshot(),currentProfile()])
    if(next===scope)return false
    scope=next;cancelRead();pendingSearch?.abort();pendingSearch=null
    resetCache()
    state.selected=null;state.cursor=null;state.selection=null;state.collapsed.clear()
    state.view=[0,initialSpan-1];state.userView=false
    q('[data-tt-search-results]').replaceChildren()
    dialog.dataset.ttStale='true'
    q('[data-tt-status]').textContent='版またはprofileが変わりました。再取得してください。'
    return true
  }
  function orderFor(events){
    if(eventOrder.source!==state.cache.events||eventOrder.filter!==state.filter||eventOrder.axis!==state.axis){
      const mode=chooseAxis(events,state.axis).mode, ordered=orderedEvents(events,state.axis)
      eventOrder={source:state.cache.events,filter:state.filter,axis:state.axis,mode,ordered,
        positions:new Map(ordered.map((e,i)=>[e.id,i]))}
    }
    return eventOrder
  }

  const draw = () => {
    syncScope()
    const events = filterEvents(viewEvents([...state.cache.events.values()]), state.filter)
    const model = buildTimeline(events, {axis: state.axis, gaps: state.cache.gaps, coverage: state.cache.coverage,
      collapsed: state.collapsed, verdicts: state.cache.verdicts})
    q('[data-tt-run]').textContent = 'run ' + currentSnapshot().slice(0, 12)
    q('[data-tt-profile]').textContent = 'profile ' + state.cache.profileId
    if (model.axisNote) q('[data-tt-status]').textContent = '軸: ' + model.axisNote
    dialog.dataset.ttAxis = model.axis
    q('[data-tt-range]').textContent = state.view ? `表示範囲 ${state.view[0]} - ${state.view[1]}` : ''
    dialog.dataset.ttView = state.view ? state.view.join(',') : ''
    q('[data-tt-cursor]').textContent = (state.cursor === null ? '' : `cursor ${state.cursor}`) + (state.selection ? ` 区間 ${state.selection.join('-')}` : '')
    dialog.dataset.ttCursor = state.cursor ?? ''
    dialog.dataset.ttSelection = state.selection ? state.selection.join(',') : ''
    const gapsHost = q('[data-tt-gaps]')
    gapsHost.replaceChildren()
    gapsHost.style.cssText = 'position:relative;height:' + (state.cache.gaps.length ? '10px' : '0')
    for (const g of state.cache.gaps) {
      if (!state.view || g.end < state.view[0] || g.start > state.view[1]) continue
      const el = node(document, 'div', {'data-gap': g.id ?? '', 'data-start': g.start, 'data-end': g.end, title: 'dump gap(線で結ばない)'})
      const left = pct(g.start, state.view), right = pct(g.end, state.view)
      el.style.cssText = `position:absolute;top:0;height:8px;left:${left}%;width:${Math.max(0.4, right - left)}%;background:repeating-linear-gradient(90deg,currentColor 0 2px,transparent 2px 4px);opacity:.5`
      gapsHost.append(el)
    }
    if (state.view) renderTimeline(document, q('[data-tt-lanes]'), model, {view: state.view, selected: state.selected, onSelect: select,
      onCollapse: id => { state.collapsed = toggleCollapse(state.collapsed, id); record({collapse: id}); draw() }})
    q('[data-tt-unobserved]').textContent = model.unobserved.length ? '未観測(期待のみ): ' + model.unobserved.join(',') : ''
    q('[data-tt-unobserved]').dataset.unobserved = model.unobserved.join(',')
    const ev = state.selected && state.cache.events.get(state.selected)
    const order=orderFor(events), index=order.positions.get(state.selected)
    const previous=order.ordered[index===undefined?order.ordered.length-1:index-1]?.id
    const next=order.ordered[index===undefined?0:index+1]?.id
    q('[data-tt-prev]').disabled=!previous;q('[data-tt-next]').disabled=!next
    q('[data-tt-prev]').onclick=()=>moveEvent(previous)
    q('[data-tt-next]').onclick=()=>moveEvent(next)
    const nav = q('[data-tt-nav]')
    nav.replaceChildren()
    dialog.dataset.ttSelected = state.selected ?? ''
    if (ev) for (const t of navigationTargets(ev)) {
      const b = node(document, 'button', {type: 'button', 'data-nav': t.kind}, t.enabled ? t.kind : t.kind + ': 根拠なし')
      b.disabled = !t.enabled
      b.onclick = async () => {
        record({navigate:t.kind,ref:t.ref,event:ev.id})
        dialog.close()
        try{
          if(await jump(t.kind,t.ref,ev)===false)throw Error('リンク先を解決できません。')
          returnButton.hidden=false
        }catch(error){
          dialog.showModal();q('[data-tt-status]').textContent=error.message
        }
      }
      nav.append(b)
    }
  }
  function sharedEvent(raw){
    if(!raw)return null
    return {snapshotId:currentSnapshot(),profileId:currentProfile(),eventId:raw.id,
      instanceId:raw.instanceRef,domainId:raw.domainRef,origin:raw.origin,
      runId:raw.runId??null,localEdge:raw.localEdge,phase:raw.phase,absoluteTime:raw.absoluteTime}
  }
  function applyShared(){
    const selection=getSelection()
    if(!selection||selection.snapshotId!==currentSnapshot()||selection.profileId!==currentProfile()){
      if(state.selected){state.selected=null;state.cursor=null}
      return
    }
    const raw=state.cache.events.get(selection.eventId)
    // A matching ID alone cannot cross instance, domain, or evidence origins.
    if(!raw||raw.instanceRef!==selection.instanceId||raw.domainRef!==selection.domainId||raw.origin!==selection.origin||
      (raw.runId??null)!==(selection.runId??null)){
      state.selected=null;state.cursor=null
      q('[data-tt-status]').textContent='共有選択は表示範囲外です。ID検索で移動できます。'
      return
    }
    if(raw.localEdge!==selection.localEdge||raw.phase!==selection.phase||
      (raw.absoluteTime?.tick??null)!==(selection.absoluteTime?.tick??null)||
      (raw.absoluteTime?.unit??null)!==(selection.absoluteTime?.unit??null)||
      (raw.absoluteTime?.base??null)!==(selection.absoluteTime?.base??null)){
      state.selected=null;state.cursor=null
      q('[data-tt-status]').textContent='共有選択の時刻または位相が一致しません。'
      return
    }
    state.selected=raw.id
    const events=viewEvents([...state.cache.events.values()])
    const mode=chooseAxis(events,state.axis).mode
    state.cursor=position(viewEvents([raw])[0],mode)
  }
  window.addEventListener('sael:selection-context',()=>{
    if(!dialog.open)return
    const prior=state.selected
    applyShared()
    if(prior!==state.selected)draw()
  })
  function moveEvent(id){
    if(!id)return
    const raw=state.cache.events.get(id)
    const event=raw&&viewEvents([raw])[0]
    if(!event)return
    const mode=eventOrder.mode||state.axis, at=position(event,mode)
    state.selected=id;state.cursor=at;state.selection=null;record({select:id})
    onSelection(sharedEvent(raw))
    if(at!==null&&state.view&&(at<state.view[0]||at>state.view[1])){
      const width=state.view[1]-state.view[0];setView([Math.max(0,at-Math.floor(width/2)),Math.max(width,at+Math.ceil(width/2))])
    }else draw()
  }
  function select(id) { moveEvent(id) }

  async function ensure() {
    syncScope()
    if (!state.view) return
    cancelRead()
    const asked = currentSnapshot(), profile=currentProfile()
    const token = ++state.token
    const needed = missingRanges([Math.max(0, state.view[0]), Math.max(0, state.view[1])], state.cache.have)
    if (!needed.length) {
      dialog.dataset.ttStale='false'
      q('[data-tt-status]').textContent=state.cache.events.size?'取得済み':'範囲内にイベントなし'
      applyShared();draw();return
    }
    const controller = pendingRead = new AbortController()
    q('[data-tt-status]').textContent = '取得中…'
    dialog.dataset.ttStale = 'true'
    try {
      for (const [from, to] of needed) {
        const response = await request(`/api/transaction-timeline/${asked}?axis=${state.axis}&from=${from}&to=${to}`, {signal:controller.signal})
        if (!response.ok) throw new Error(response.status === 409 ? 'スナップショットを再読込してください' : '取得できません')
        const data = await response.json()
        if(syncScope()){draw();return ensure()}
        if (token !== state.token || asked !== currentSnapshot() || profile!==currentProfile()) return
        const accepted = acceptTimelineResponse(data, asked, state.axis, profile)
        if (!accepted.ok) throw new Error('版または軸が一致しない応答を破棄しました')
        record({fetch: [from, to], events: data.events.length, status: data.status})
        for (const id of data.unplaced) state.unplaced.add(id)
        if (data.status !== 'ok') {
          resetCache()
          q('[data-tt-status]').textContent = '未判定: ' + (data.reason || '')
          q('[data-tt-lanes]').replaceChildren()
          dialog.dataset.ttStale = 'false'
          return
        }
        state.cache = {...mergeWindow(state.cache, data), verdicts: acceptVerdicts(data.verdicts), profileId: data.profileId, extent: data.extent}
        if (!state.userView && data.extent && state.view[0] === 0 && state.view[1] === initialSpan - 1) {
          state.view = [data.extent[0], Math.max(data.extent[0] + 1, Math.min(data.extent[1], data.extent[0] + initialSpan - 1))]
          return ensure()
        }
      }
      dialog.dataset.ttStale = 'false'
      q('[data-tt-status]').textContent = state.cache.events.size ? '取得済み' : '範囲内にイベントなし'
      if (state.unplaced.size) q('[data-tt-status]').textContent += ` / 位置未定 ${state.unplaced.size} 件(この軸では描画しない)`
      dialog.dataset.ttUnplaced = [...state.unplaced].join(',')
      applyShared();draw()
    } catch (error) {
      if(syncScope()){draw();return ensure()}
      if (controller.signal.aborted || token !== state.token || asked !== currentSnapshot() || profile!==currentProfile()) return
      const banner = stateBanner('error', state.cache.events.size > 0)
      q('[data-tt-status]').textContent = error.message + (banner.retry ? ' (直前の表示を維持。再読込できます)' : '')
      dialog.dataset.ttStale = 'true'
      if (banner.keepPrevious) draw()
    } finally {
      if (pendingRead === controller) pendingRead=null
    }
  }

  const setView = (view, user = true) => { syncScope();state.view = view; state.userView = user; record({view}); draw(); return ensure() }
  q('[data-tt-zoom-in]').onclick = () => setView(zoom(state.view, 2, state.cursor))
  q('[data-tt-zoom-out]').onclick = () => setView(zoom(state.view, 0.5, state.cursor))
  q('[data-tt-pan-left]').onclick = () => setView(pan(state.view, -Math.max(1, Math.round((state.view[1] - state.view[0]) / 4))))
  q('[data-tt-pan-right]').onclick = () => setView(pan(state.view, Math.max(1, Math.round((state.view[1] - state.view[0]) / 4))))
  q('[data-tt-filter]').oninput = e => { state.filter = e.target.value; record({filterChanged: true}); draw() }
  q('[data-tt-axis]').onchange = e => {
    state.axis = e.target.value
    state.selected=null;state.cursor=null;state.selection=null;onSelection(null)
    resetCache()
    state.userView = false
    record({axis: state.axis})
    setView([0, initialSpan - 1], false)
  }
  q('[data-tt-reload]').onclick = () => { resetCache(); state.userView = false; setView([0, initialSpan - 1], false) }
  q('[data-tt-ruler]').onclick = e => {
    if (!state.view) return
    const rect = e.currentTarget.getBoundingClientRect()
    const at = Math.round(state.view[0] + (e.clientX - rect.left) / Math.max(1, rect.width) * (state.view[1] - state.view[0]))
    if (e.shiftKey && state.cursor !== null) { state.selection = selectRange(state.cursor, at); record({selection: state.selection}) }
    else { state.cursor = at; state.selection = null; state.selected=null;onSelection(null);record({cursor: at}) }
    draw()
  }
  async function search(offset=0){
    syncScope()
    pendingSearch?.abort()
    const results=q('[data-tt-search-results]'), term=q('[data-tt-search]').value.trim()
    results.replaceChildren()
    if(!term)return
    const controller=pendingSearch=new AbortController(), asked=currentSnapshot(), profile=currentProfile(), axis=state.axis
    results.textContent='IDを検索中…'
    try{
      const params=new URLSearchParams({axis,q:term,offset:String(offset)})
      const response=await request(`/api/transaction-timeline-search/${asked}?${params}`,{signal:controller.signal})
      if(!response.ok)throw Error('検索できません。')
      const data=await response.json()
      if(controller.signal.aborted||asked!==currentSnapshot()||profile!==currentProfile()||axis!==state.axis)return
      if(data.snapshotId!==asked||data.profileId!==profile||data.axis!==axis||!Array.isArray(data.items))
        throw Error('版または軸が一致しない検索結果を破棄しました。')
      results.replaceChildren()
      if(data.status!=='ok'){results.textContent='未判定: '+(data.reason||'');return}
      record({search:true,hits:data.total})
      if(!data.total){results.textContent='一致するIDはありません';return}
      const navigate=async hit=>{
        if(!Number.isSafeInteger(hit.position)||hit.position<0)return
        if(!state.cache.events.has(hit.id)){
          const width=state.view?state.view[1]-state.view[0]:initialSpan-1
          const start=Math.max(0,hit.position-Math.floor(width/2))
          await setView([start,start+width])
        }
        if(asked===currentSnapshot()&&profile===currentProfile()&&axis===state.axis)moveEvent(hit.id)
      }
      for(const hit of data.items){
        const b=node(document,'button',{type:'button','data-tt-search-id':hit.id},hit.id+' · '+hit.transactionRef+' · '+laneOriginLabel(hit.origin))
        b.disabled=!Number.isSafeInteger(hit.position)||hit.position<0
        b.onclick=()=>navigate(hit);results.append(b)
      }
      if(offset>0){const b=node(document,'button',{type:'button'},'前の結果');b.onclick=()=>search(Math.max(0,offset-100));results.append(b)}
      if(offset+data.items.length<data.total){const b=node(document,'button',{type:'button'},'次の結果');b.onclick=()=>search(offset+data.items.length);results.append(b)}
      if(data.total===1&&data.items.length===1)await navigate(data.items[0])
    }catch(error){if(!controller.signal.aborted)results.textContent=error.message}
  }
  q('[data-tt-search-go]').onclick=()=>search()
  q('[data-close]').onclick = () => dialog.close()
  dialog.addEventListener('close', ()=>{cancelRead();pendingSearch?.abort()})
  button.onclick = () => {
    returnButton.hidden=true
    syncScope()
    dialog.showModal()
    if (!state.view) {
      resetCache()
      state.userView = false
      setView([0, initialSpan - 1], false)
    } else {
      record({restore: state.selected})
      draw()
      ensure()
    }
  }
}
