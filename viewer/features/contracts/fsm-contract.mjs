// FSM GUI/integration (docs/41 9.4): reads the snapshot-pinned /api/fsm/{snapshot} and reuses the
// docs/73 editor view-model. Facts the API does not state are shown as 未判定, never as a value.
import {edgeViews, stateViews, selectionSync, diagnosticsView, applyLayout, semanticDigest} from '../operation-combination/fsm-editor.mjs'

const text = v => v == null || v === 'unknown' ? '未判定' : String(v)
const STATE_TEXT = {ok: '問題なし', issue: '要確認', unknown: '未判定'}

export function acceptResponse(result, snapshot, profile) {
  if (!result || typeof result !== 'object') return {ok: false, reason: 'invalid'}
  if (result.snapshotId !== snapshot) return {ok: false, reason: 'snapshot-mismatch'}
  if (profile != null && result.profileId !== profile) return {ok: false, reason: 'profile-mismatch'}
  return {ok: true}
}

export function fsmView(entry, layout) {
  if (!entry || entry.status !== 'ok' || !entry.fsm) {
    return {id: entry && entry.id, status: 'invalid', reason: (entry && entry.reason) || '取得できません', states: [], edges: [], diagnostics: diagnosticsView({})}
  }
  const priority = new Map(entry.fsm.transitions.map(t => [t.id, t.priority]))
  const guard = new Map(entry.fsm.transitions.map(t => [t.id, t.guard]))
  const pos = (layout && layout.nodePositions) || {}
  return {
    id: entry.id, status: 'ok', digest: semanticDigest(entry.fsm),
    states: stateViews(entry.fsm).map(s => ({...s, x: pos[s.id] ? pos[s.id].x : null, y: pos[s.id] ? pos[s.id].y : null})),
    edges: edgeViews(entry.fsm).map(e => ({...e, guardText: text(guard.get(e.id)), priorityText: text(priority.get(e.id))})),
    diagnostics: diagnosticsView(entry.coreDiagnostics),
  }
}

export function moveState(layout, id, dx) {
  const current = (layout.nodePositions || {})[id] || {x: 0, y: 0}
  return applyLayout(layout, {type: 'move', id, x: current.x + dx, y: current.y})
}

export {selectionSync, STATE_TEXT}

export function setupFsmContract(button, {request, snapshot, currentSnapshot = () => snapshot.snapshotId}) {
  const dialog = document.createElement('dialog')
  dialog.id = 'fsm-view'
  dialog.className = 'decision-preview'
  dialog.setAttribute('aria-label', 'FSM')
  dialog.innerHTML = '<header><strong>FSM</strong><button data-fsm-reload>再読込</button><button data-close>閉じる</button></header>' +
    '<p role="status" data-fsm-status></p><div data-fsm-body></div>'
  document.body.append(dialog)
  const $ = s => dialog.querySelector(s)
  let result = null, active = null, selected = null
  const layouts = new Map()
  const cell = (tr, value, attrs = {}) => { const td = document.createElement('td'); td.textContent = value; Object.assign(td.dataset, attrs); tr.append(td); return td }
  const render = () => {
    const body = $('[data-fsm-body]')
    body.replaceChildren()
    dialog.dataset.fsmVersion = result ? result.snapshotId : ''
    if (!result || result.status !== 'ok') return
    for (const entry of result.fsms) {
      const layout = layouts.get(entry.id) || {fsmRef: entry.id, layoutRevision: 0, nodePositions: {}, edgeRoutes: {}, viewport: {x: 0, y: 0, zoom: 1}}
      const view = fsmView(entry, layout)
      const section = document.createElement('section')
      section.dataset.fsmId = entry.id
      section.dataset.fsmDigest = view.digest || ''
      if (view.status !== 'ok') { section.textContent = entry.id + ': ' + view.reason; body.append(section); continue }
      const states = document.createElement('table')
      for (const s of view.states) {
        const tr = document.createElement('tr')
        tr.dataset.fsmState = s.id
        cell(tr, s.id); cell(tr, s.label); cell(tr, s.initial ? '初期' : '初期状態 未判定'); cell(tr, s.x == null ? '' : 'x=' + s.x)
        const move = document.createElement('button')
        move.dataset.fsmMove = s.id; move.textContent = '→'
        move.onclick = () => { layouts.set(entry.id, moveState(layout, s.id, 40)); render() }
        const td = document.createElement('td'); td.append(move); tr.append(td)
        states.append(tr)
      }
      const edges = document.createElement('table')
      for (const e of view.edges) {
        const tr = document.createElement('tr')
        tr.dataset.fsmEdge = e.id
        tr.setAttribute('aria-selected', String(selected === e.id))
        cell(tr, e.id); cell(tr, e.from + '→' + e.to); cell(tr, e.guardText); cell(tr, '優先順位: ' + e.priorityText)
        tr.onclick = () => { selected = e.id; render(); dialog.dispatchEvent(new CustomEvent('sael:fsm-select', {detail: selectionSync(entry.fsm, {kind: 'edge', id: e.id}).event.detail})) }
        edges.append(tr)
      }
      const diag = document.createElement('ul')
      for (const d of view.diagnostics) {
        const li = document.createElement('li')
        li.dataset.fsmDiagnostic = d.kind; li.dataset.state = d.state
        li.textContent = d.kind + ': ' + STATE_TEXT[d.state] + (d.refs.length ? ' (' + d.refs.join(', ') + ')' : '')
        diag.append(li)
      }
      section.append(states, edges, diag)
      body.append(section)
    }
    if (result.excluded) { const p = document.createElement('p'); p.dataset.fsmExcluded = result.excluded; p.textContent = '別profile/版の記録 ' + result.excluded + ' 件を除外'; body.append(p) }
  }
  const load = async () => {
    active?.abort()
    const controller = active = new AbortController()
    const asked = currentSnapshot()
    $('[data-fsm-status]').textContent = '取得中…'
    dialog.dataset.fsmStale = 'true'
    try {
      const response = await request('/api/fsm/' + asked, {signal: controller.signal})
      if (!response.ok) throw new Error(response.status === 409 ? 'スナップショットを再読込してください' : '取得できません')
      const data = await response.json()
      if (controller.signal.aborted || asked !== currentSnapshot()) return
      const verdict = acceptResponse(data, asked)
      if (!verdict.ok) throw new Error('版が一致しない応答を破棄しました (' + verdict.reason + ')')
      result = data
      dialog.dataset.fsmStale = 'false'
      $('[data-fsm-status]').textContent = data.status === 'ok' ? '取得済み (profile ' + data.profileId + ')' : '未判定: ' + (data.reason || '')
      render()
    } catch (error) {
      if (error.name !== 'AbortError') { result = null; $('[data-fsm-status]').textContent = error.message; render() }
    }
  }
  $('[data-close]').onclick = () => dialog.close()
  $('[data-fsm-reload]').onclick = load
  button.onclick = () => { dialog.showModal(); load() }
}
