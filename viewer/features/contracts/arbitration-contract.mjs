// Render helpers for the Core-provided arbitration contract; no rule logic lives here.
const UNJUDGED = '未判定'
const UNKNOWN = 'unknown'

export function formatPointerUpdate(contract) {
  const u = contract && contract.pointerUpdate
  if (!u || u.formula === UNKNOWN || u.event === UNKNOWN) return UNJUDGED
  return `${u.formula} @${u.event} (${u.anchor}${u.text ? `: ${u.text}` : ''})`
}

export function formatEligibility(contract) {
  const e = contract && contract.eligibility
  if (!e) return UNJUDGED
  const rule = e.rule === UNKNOWN ? UNJUDGED : e.rule
  return `${rule} (${e.anchor}${e.text ? `: ${e.text}` : ''})`
}

export function timelineRows(timeline) {
  const stale = timeline.status === 'stale'
  return timeline.events.map(e => {
    const unknownPointer = e.pointerPre === UNKNOWN || e.pointerPost === UNKNOWN
    const pointer = unknownPointer ? UNJUDGED : e.pointerPre === e.pointerPost ? String(e.pointerPost) : `${e.pointerPre} -> ${e.pointerPost}`
    const participant = value => value === undefined ? UNJUDGED : value === null ? '-' : String(value)
    return { cycle: e.cycle, kind: e.kind, requester: e.requester ?? '-', pointer, stale,
      presented: participant(e.presented), owner: participant(e.owner) }
  })
}

// Timeline events are typed in by the user as a JSON array; the Core validates their shape.
export function parseTimelineEvents(text) {
  if (!text.trim()) return null
  let events
  try {
    events = JSON.parse(text)
  } catch {
    throw Error('時系列はJSONで入力してください')
  }
  if (!Array.isArray(events)) throw Error('時系列はJSON配列で入力してください')
  return events
}

function cell(row, text, state, field) {
  const td = document.createElement('td')
  td.textContent = text
  if (field) td.dataset.field = field
  if (state) td.dataset.state = state
  row.append(td)
}

// payload: Core `data` of /api/v1/arbitration-contract; context: the snapshot/profile the screen is pinned to.
export function renderArbitrationContract(host, payload, context) {
  host.replaceChildren()
  const contract = payload && payload.contract
  if (!contract) {
    const none = document.createElement('p')
    none.dataset.status = 'missing'
    none.textContent = UNJUDGED
    host.append(none)
    return
  }
  const stale = contract.snapshot !== context.snapshot || contract.profile !== context.profile ||
    (context.artifact != null && payload.artifactId !== context.artifact)
  host.dataset.state = stale ? 'stale' : 'current'
  const head = document.createElement('p')
  head.dataset.role = 'status'
  head.textContent = stale ? '版またはprofileが現在と異なります（古い結果）' : `${contract.snapshot} / ${contract.profile}`
  host.append(head)

  const eligibility = document.createElement('p')
  eligibility.dataset.role = 'eligibility'
  eligibility.dataset.state = contract.eligibility?.rule && contract.eligibility.rule !== UNKNOWN ? (stale ? 'stale' : 'specified') : 'unknown'
  eligibility.textContent = '許可条件: ' + formatEligibility(contract)
  host.append(eligibility)
  const addAnchor = (parent, id) => {
    if (stale || typeof id !== 'string' || !id || typeof context.onAnchor !== 'function') return
    const button = document.createElement('button')
    button.type = 'button'
    button.dataset.anchor = id
    button.textContent = '原文 ' + id
    button.onclick = () => context.onAnchor(id)
    parent.append(button)
  }
  addAnchor(eligibility, contract.eligibility?.anchor)

  const update = document.createElement('p')
  update.dataset.role = 'pointer-update'
  const updateKnown = formatPointerUpdate(contract) !== UNJUDGED
  update.dataset.state = updateKnown ? (stale ? 'stale' : 'specified') : 'unknown'
  update.textContent = 'pointer更新式: ' + formatPointerUpdate(contract)
  host.append(update)
  addAnchor(update, contract.pointerUpdate?.anchor)

  const fair = document.createElement('p')
  fair.dataset.role = 'fairness'
  const fairnessStatus = payload.fairnessJudgment?.status || UNKNOWN
  fair.dataset.state = stale ? 'stale' : fairnessStatus
  fair.textContent = '公平性: ' + (stale ? '古い結果' : fairnessStatus === UNKNOWN ? UNJUDGED : fairnessStatus)
  host.append(fair)

  const table = document.createElement('table')
  table.dataset.role = 'requester-table'
  table.innerHTML = '<thead><tr><th>requester</th><th>request</th><th>eligible</th></tr></thead><tbody></tbody>'
  const rt = payload.requesterTable
  if (rt) {
    for (const r of rt.rows) {
      const tr = document.createElement('tr')
      tr.dataset.requester = r.requester
      cell(tr, r.requester)
      cell(tr, r.request == null ? UNJUDGED : r.request ? '1' : '0', null, 'request')
      cell(tr, r.eligible === null ? UNJUDGED : r.eligible ? 'はい' : 'いいえ',
        stale ? 'stale' : r.eligible === null ? UNKNOWN : 'known', 'eligible')
      table.tBodies[0].append(tr)
    }
    const sel = document.createElement('p')
    sel.dataset.role = 'selected'
    sel.dataset.state = stale ? 'stale' : rt.selected === UNKNOWN ? UNKNOWN : 'known'
    sel.textContent = '選択: ' + (rt.selected === UNKNOWN ? UNJUDGED : rt.selected ?? 'なし')
    host.append(table, sel)
  } else {
    host.append(table)
  }

  const tl = document.createElement('table')
  tl.dataset.role = 'timeline'
  tl.innerHTML = '<thead><tr><th>cycle</th><th>event</th><th>requester</th><th>提示中 grant</th><th>owner</th><th>pointer</th></tr></thead><tbody></tbody>'
  for (const r of timelineRows(payload.timeline)) {
    const tr = document.createElement('tr')
    tr.dataset.cycle = String(r.cycle)
    cell(tr, String(r.cycle)); cell(tr, r.kind, null, 'kind'); cell(tr, String(r.requester))
    cell(tr, r.presented, stale ? 'stale' : null, 'presented')
    cell(tr, r.owner, stale ? 'stale' : null, 'owner')
    const pointerState = r.stale || stale ? 'stale' : r.pointer === UNJUDGED ? UNKNOWN : 'known'
    cell(tr, r.pointer, pointerState, 'pointer')
    tl.tBodies[0].append(tr)
  }
  host.append(tl)

  const unknowns = document.createElement('ul')
  unknowns.dataset.role = 'unknowns'
  for (const name of contract.unknowns) {
    const li = document.createElement('li')
    li.textContent = `${name}: ${UNJUDGED}`
    unknowns.append(li)
  }
  host.append(unknowns)
  const issues = document.createElement('ul')
  issues.dataset.role = 'issues'
  for (const i of payload.timeline.issues) {
    const li = document.createElement('li')
    li.textContent = `cycle ${i.cycle}: ${i.issue}`
    issues.append(li)
  }
  host.append(issues)
}

export function setupArbitrationContract(button, { request, snapshot, files, onAnchor }) {
  const dialog = document.createElement('dialog')
  dialog.className = 'decision-preview'
  dialog.setAttribute('aria-label', 'Arbitration契約')
  dialog.innerHTML = '<header><strong>Arbitration契約</strong><button data-close>閉じる</button></header>' +
    '<p>requester条件表・grant/accept時系列・pointer更新式を表示します。仕様に無い規則は未判定です。</p>' +
    '<label>仕様書 <select data-file></select></label> ' +
    '<label>request <input data-requests placeholder="例 11" size="8"></label> ' +
    '<label>state <input data-state placeholder="例 IDLE" size="8"></label> ' +
    '<label>時系列(JSON) <textarea data-events rows="3" cols="50" placeholder=\'[{"cycle":1,"kind":"grant_present","requester":1}]\'></textarea></label> ' +
    '<button data-load>表示</button><p role="status" data-status></p><div data-host></div>'
  document.body.append(dialog)
  const $ = selector => dialog.querySelector(selector)
  for (const item of files.filter(f => f.artifactKind === 'spec')) {
    const option = document.createElement('option')
    option.value = item.id; option.textContent = item.path || item.id; $('[data-file]').append(option)
  }
  let active = null
  async function load() {
    active?.abort()
    const controller = new AbortController()
    active = controller
    const query = new URLSearchParams({ profile: snapshot.profileId, snapshot: snapshot.snapshotId, artifact: $('[data-file]').value })
    if ($('[data-requests]').value) query.set('requests', $('[data-requests]').value)
    if ($('[data-state]').value) query.set('state', $('[data-state]').value)
    let events
    try {
      events = parseTimelineEvents($('[data-events]').value)
    } catch (error) {
      $('[data-status]').textContent = error.message
      $('[data-host]').replaceChildren()
      return
    }
    if (events) query.set('events', JSON.stringify(events))
    $('[data-status]').textContent = '取得中…'
    try {
      const response = await request('/api/v1/arbitration-contract?' + query, {
        signal: controller.signal, headers: { 'X-SAEL-Session': snapshot.session || '' } })
      const result = await response.json()
      if (!response.ok) throw Error(result.message || '取得できませんでした')
      if (controller.signal.aborted) return
      $('[data-status]').textContent = ''
      renderArbitrationContract($('[data-host]'), result.data, { snapshot: snapshot.snapshotId, profile: snapshot.profileId,
        artifact: $('[data-file]').value,
        onAnchor: id => { dialog.close(); onAnchor?.(id) } })
    } catch (error) {
      if (!controller.signal.aborted) { $('[data-status]').textContent = error.message; $('[data-host]').replaceChildren() }
    }
  }
  $('[data-load]').onclick = load
  for (const selector of ['[data-file]', '[data-requests]', '[data-state]', '[data-events]']) {
    $(selector).addEventListener('input', () => {
      active?.abort()
      $('[data-host]').replaceChildren()
      $('[data-status]').textContent = '入力が変わりました。表示を更新してください。'
    })
  }
  $('[data-close]').onclick = () => dialog.close()
  dialog.onclose = () => { active?.abort(); active = null }
  button.onclick = () => { dialog.showModal(); load() }
}
