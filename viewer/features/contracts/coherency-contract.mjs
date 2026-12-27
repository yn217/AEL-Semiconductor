// Presents Core coherency view rows; never judges. Absent/unknown values show as 未判定, not as a value.
const UNDECIDED = '未判定'
const shown = (v) => (v === null || v === undefined || v === 'unknown' ? UNDECIDED
  : Array.isArray(v) ? (v.length ? v.join(',') : '(なし)') : String(v))
const outcomesText = (v) => (Array.isArray(v) ? (v.length ? v.map((o) => JSON.stringify(o)).join(' | ') : '(なし)') : UNDECIDED)
const provenance = (r) => ` [承認=${shown(r.approvalState)} instance=${shown(r.instancePath)}]`

export function acceptCoherencyResponse(result, snapshot) {
  if (!result || typeof result !== 'object' || !Array.isArray(result.lines) ||
      !Array.isArray(result.timeline) || !Array.isArray(result.litmus)) return { ok: false, reason: 'invalid' }
  if (result.snapshotId !== snapshot) return { ok: false, reason: 'snapshot-mismatch' }
  return { ok: true }
}

function jumps(doc, row, stale, jump) {
  const wrap = doc.createElement('span')
  const anchors = Array.isArray(row.sourceAnchorRefs) ? row.sourceAnchorRefs : []
  for (const anchor of anchors.length ? anchors : [null]) {
    const b = doc.createElement('button')
    b.dataset.jump = 'spec'
    b.dataset.anchor = anchor || ''
    b.textContent = anchor ? '仕様: ' + anchor : '仕様: 根拠なし'
    b.disabled = !anchor || stale
    b.onclick = () => { if (anchor && !stale) jump(anchor, 'spec') }
    wrap.append(b)
  }
  return wrap
}

function row(doc, parent, kind, r, text, stale, jump) {
  const el = doc.createElement('div')
  el.dataset.row = kind
  el.dataset.status = r.status
  if (r.recordId) el.dataset.id = r.recordId
  el.textContent = text
  el.append(jumps(doc, r, stale, jump))
  parent.append(el)
}

export function renderCoherency(doc, host, view, { current, jump = () => {} }) {
  host.replaceChildren()
  const stale = !view || view.snapshotId !== current
  for (const line of (view && view.lines) || []) {
    const sec = doc.createElement('section')
    sec.dataset.line = line.lineRef
    const h = doc.createElement('h3')
    h.textContent = `line ${line.lineRef}`
    sec.append(h)
    for (const r of line.rows) {
      const text = r.status === 'observed'
        ? `${r.agentRef}: 状態=${shown(r.state)} owner=${shown(r.owner)} sharers=${shown(r.sharers)} dirty=${shown(r.dirty)} transient=${shown(r.transientRefs)}`
        : `${r.agentRef ?? ''}: ${UNDECIDED} (${r.reason})`
      row(doc, sec, 'line-state', r, text + provenance(r), stale, jump)
    }
    host.append(sec)
  }
  for (const agent of (view && view.timeline) || []) {
    const sec = doc.createElement('section')
    sec.dataset.agent = agent.agentRef
    const h = doc.createElement('h3')
    h.textContent = `agent ${agent.agentRef}`
    sec.append(h)
    for (const e of agent.ordered) row(doc, sec, 'timeline', e, `t=${e.time} ${shown(e.kind)} ${e.lineRef}` + provenance(e), stale, jump)
    for (const e of agent.unordered) {
      row(doc, sec, 'timeline-unordered', e, `順序${UNDECIDED}: ${shown(e.kind)} ${e.lineRef} (${e.reason})` + provenance(e), stale, jump)
    }
    host.append(sec)
  }
  for (const lit of (view && view.litmus) || []) {
    const sec = doc.createElement('section')
    sec.dataset.litmus = lit.litmusId
    const h = doc.createElement('h3')
    h.textContent = `litmus ${lit.litmusId}`
    sec.append(h)
    const expect = doc.createElement('p')
    expect.dataset.expect = 'litmus'
    expect.textContent = `期待 許可: ${outcomesText(lit.allowedOutcomes)} / 禁止: ${outcomesText(lit.forbiddenOutcomes)}`
    sec.append(expect)
    for (const r of lit.results) {
      const verdict = r.status === 'pass' ? '許可outcome' : r.status === 'fail' ? '禁止outcome' : UNDECIDED
      row(doc, sec, 'litmus', { ...r, sourceAnchorRefs: r.sourceAnchorRefs ?? lit.sourceAnchorRefs },
        `${r.observationId ?? ''} ${r.outcome ? JSON.stringify(r.outcome) : ''}: ${verdict}${r.reason ? ' (' + r.reason + ')' : ''}`, stale, jump)
    }
    host.append(sec)
  }
  if (view && view.analysis !== undefined) renderAnalysis(doc, host, view.analysis)
}

const evidence = (f) => [
  f.code && `code=${f.code}`, f.invariant && `invariant=${f.invariant}`,
  f.lineRef !== undefined && `line=${shown(f.lineRef)}`, f.agents && `agents=${shown(f.agents)}`,
  f.agentRef && `agent=${f.agentRef}`, f.kind && `kind=${f.kind}`, f.phase && `phase=${f.phase}`,
  f.reason && `reason=${f.reason}`].filter(Boolean).join(' ')

function findingRow(doc, parent, label, f) {
  const el = doc.createElement('div')
  el.dataset.row = 'finding'
  el.dataset.status = f.status ?? 'unknown'
  if (f.code) el.dataset.code = f.code
  el.textContent = `${label}: ${shown(f.status)} ${evidence(f)}`.trimEnd()
  parent.append(el)
}

function renderAnalysis(doc, host, analysis) {
  const sec = doc.createElement('section')
  sec.dataset.analysis = 'coherency'
  const h = doc.createElement('h3')
  h.textContent = '検出結果'
  sec.append(h)
  const line = analysis && analysis.lineCoherence
  if (!line) {
    const p = doc.createElement('p')
    p.dataset.analysisStatus = 'unknown'
    p.textContent = `${UNDECIDED}: ${shown(analysis && analysis.reason)}`
    sec.append(p)
  } else {
    for (const f of line.model || []) findingRow(doc, sec, 'モデル', f)
    for (const f of line.invariants || []) findingRow(doc, sec, `不変条件 ${shown(f.invariant)}`, f)
    for (const f of line.operations || []) findingRow(doc, sec, '操作', f)
    for (const f of line.declarations || []) findingRow(doc, sec, '宣言', f)
    for (const [i, j] of (line.conflicts && line.conflicts.conflicts) || []) {
      const el = doc.createElement('div')
      el.dataset.row = 'finding'
      el.dataset.status = 'conflict'
      el.textContent = `同一line競合: 操作#${i} と #${j}`
      sec.append(el)
    }
  }
  const ordering = analysis && analysis.memoryOrdering
  if (ordering) {
    findingRow(doc, sec, 'メモリ順序', { status: ordering.status, reason: ordering.reason })
    for (const f of ordering.barriers || []) findingRow(doc, sec, 'バリア', f)
  }
  host.append(sec)
}

export function setupCoherency(button, { request, snapshot, currentSnapshot = () => snapshot.snapshotId, jump }) {
  const dialog = document.createElement('dialog')
  dialog.id = 'coherency-view'
  dialog.className = 'decision-preview'
  dialog.setAttribute('aria-label', 'コヒーレンシ')
  dialog.innerHTML = '<header><strong>コヒーレンシ</strong><button data-co-reload>再読込</button><button data-close>閉じる</button></header>' +
    '<p role="status" data-co-status></p><div data-co-body></div>'
  document.body.append(dialog)
  const status = dialog.querySelector('[data-co-status]')
  const body = dialog.querySelector('[data-co-body]')
  let active = null
  const load = async () => {
    active?.abort()
    const controller = active = new AbortController()
    const asked = currentSnapshot()
    status.textContent = '取得中…'
    dialog.dataset.coStale = 'true'
    try {
      const response = await request('/api/coherency/' + asked, { signal: controller.signal })
      if (!response.ok) throw new Error(response.status === 409 ? 'スナップショットを再読込してください' : '取得できません')
      const data = await response.json()
      if (controller.signal.aborted || asked !== currentSnapshot()) return
      if (!acceptCoherencyResponse(data, asked).ok) throw new Error('版が一致しない応答を破棄しました')
      dialog.dataset.coVersion = data.snapshotId
      dialog.dataset.coStale = 'false'
      status.textContent = data.status === 'ok' ? '取得済み (profile ' + data.profileId + ')' : UNDECIDED + ': ' + (data.reason || '')
      renderCoherency(document, body, data, { current: asked, jump: (anchor, kind) => { dialog.dataset.coJump = kind + ':' + anchor; jump?.(anchor, kind) } })
    } catch (error) {
      if (error.name !== 'AbortError') { status.textContent = error.message; body.replaceChildren() }
    }
  }
  dialog.querySelector('[data-close]').onclick = () => dialog.close()
  dialog.querySelector('[data-co-reload]').onclick = load
  button.onclick = () => { dialog.showModal(); load() }
}
