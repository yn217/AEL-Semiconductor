// Presents Core address-space judgements; never recomputes overlap or hits.
function target(kind, anchor) {
  return anchor ? { kind, anchor } : { kind, missing: true, label: '根拠なし' }
}

export function evidenceTargets(evidence) {
  return {
    decodeRtl: target('decodeRtl', evidence && evidence.decodeAnchor),
    errorSpec: target('errorSpec', evidence && evidence.errorSpecAnchor)
  }
}

export function isCurrent(result, current) {
  return !!result && result.snapshot === current.snapshot && result.profile === current.profile
}

export function regionRows(analysis, current) {
  const stale = !isCurrent(analysis, current)
  return analysis.regions.map(r => ({
    id: r.id, status: r.status, reason: r.reason, stale, ...evidenceTargets(r)
  }))
}

export function overlapRows(analysis, current) {
  const stale = !isCurrent(analysis, current)
  return analysis.overlaps.map(o => ({
    regions: o.regions, kind: o.kind, decodeWinner: o.decodeWinner, stale,
    targets: o.evidence.map(evidenceTargets)
  }))
}

export function accessRow(result, current) {
  const stale = !isCurrent(result, current)
  return {
    result: stale ? 'stale' : result.result,
    reason: stale ? 'snapshot/profile changed' : result.reason,
    regions: result.regions, targets: result.evidence.map(evidenceTargets)
  }
}

export function selectRow(row, kind, selection) {
  const t = (row.targets ? row.targets[0] : row)[kind]
  if (!t || t.missing) return { ...selection, missing: kind }
  return { ...selection, missing: null, anchor: t.anchor, kind: t.kind }
}

const UNDECIDED = '未判定'
const shown = (v) => (v === null || v === undefined || v === 'unknown' ? UNDECIDED : String(v))
const extentText = (r) => (r.status === 'ok' ? `${r.base}..${r.end}` : r.status === 'invalid' ? '範囲不正' : UNDECIDED)
const evidenceText = (o) => (o.aliasReasons && o.aliasReasons.length ? ` 理由: ${o.aliasReasons.join('; ')}` : '')

export function acceptAddressSpaceResponse(result, snapshot, profile) {
  if (!result || typeof result !== 'object' || !Array.isArray(result.spaces)) return { ok: false, reason: 'invalid' }
  if (result.snapshotId !== snapshot) return { ok: false, reason: 'snapshot-mismatch' }
  if (profile != null && result.profileId !== profile) return { ok: false, reason: 'profile-mismatch' }
  return { ok: true }
}

function jumpButtons(doc, row, anchors, stale, jump) {
  const wrap = doc.createElement('span')
  const kinds = [['decodeRtl', 'decode RTL', row.decodeAnchor], ['errorSpec', 'エラー仕様', row.errorSpecAnchor]]
  for (const a of anchors || []) kinds.push(['source', '根拠 ' + a, a])
  for (const [kind, label, anchor] of kinds) {
    const b = doc.createElement('button')
    b.dataset.jump = kind
    b.dataset.anchor = anchor || ''
    b.textContent = anchor ? label : label + ': 根拠なし'
    b.disabled = !anchor || stale
    b.onclick = () => { if (anchor && !stale) jump(anchor, kind) }
    wrap.append(b)
  }
  return wrap
}

export function renderAddressSpace(doc, host, view, { current, jump = () => {} }) {
  host.replaceChildren()
  const stale = !view || view.snapshotId !== current
  for (const space of (view && view.spaces) || []) {
    const sec = doc.createElement('section')
    sec.dataset.space = space.id
    sec.dataset.status = space.status
    const head = doc.createElement('h3')
    head.textContent = `${space.id}: ${space.status === 'ok' ? '解析済み' : UNDECIDED + (space.reason ? ' (' + space.reason + ')' : '')}`
    sec.append(head)
    for (const r of space.regions) {
      const tr = doc.createElement('div')
      tr.dataset.row = 'region'
      tr.dataset.id = r.id
      tr.dataset.status = r.status
      tr.textContent = `区間 ${r.id}: ${extentText(r)} ${r.status}${r.reason ? ' ' + r.reason : ''}`
      tr.append(jumpButtons(doc, r, r.sourceAnchorRefs, stale,
        (anchor, kind) => jump(anchor, kind, { space: space.id, kind: 'region', id: r.id })))
      sec.append(tr)
    }
    for (const [index, o] of space.overlaps.entries()) {
      const tr = doc.createElement('div')
      tr.dataset.row = 'overlap'
      tr.dataset.rowIndex = String(index)
      const open = (anchor, kind) => jump(anchor, kind, { space: space.id, kind: 'overlap', id: String(index) })
      tr.dataset.regions = o.regions.join(',')
      tr.dataset.winner = o.decodeWinner
      tr.textContent = `重複 ${o.regions.join('/')}: ${o.kind} 範囲 ${o.start}..${o.end} 優先=${shown(o.decodeWinner)} alias=${shown(o.aliasVerdict)}${evidenceText(o)}`
      for (const [index, evidence] of (o.evidence || []).entries()) {
        const item = doc.createElement('span')
        item.dataset.evidenceIndex = String(index)
        item.append(jumpButtons(doc, evidence, [], stale, open))
        tr.append(item)
      }
      tr.append(jumpButtons(doc, {}, o.sourceAnchorRefs, stale, open))
      sec.append(tr)
    }
    for (const a of space.accesses) {
      const tr = doc.createElement('div')
      tr.dataset.row = 'access'
      tr.dataset.id = a.id
      tr.dataset.result = a.result
      const result = a.snapshot !== view.snapshotId ? 'stale' : a.result
      tr.textContent = `アクセス ${a.id}: ${result === 'unknown' ? UNDECIDED : result}${a.reason ? ' ' + a.reason : ''}`
      tr.append(jumpButtons(doc, {}, a.sourceAnchorRefs, stale || result === 'stale',
        (anchor, kind) => jump(anchor, kind, { space: space.id, kind: 'access', id: a.id })))
      sec.append(tr)
    }
    host.append(sec)
  }
  for (const f of (view && view.findings) || []) {
    const note = doc.createElement('div')
    note.dataset.finding = f.code
    note.textContent = `${f.code} ${f.id ?? ''}: ${f.detail}`
    host.append(note)
  }
}

export function setupAddressSpace(button, { request, snapshot, currentSnapshot = () => snapshot.snapshotId, jump }) {
  const dialog = document.createElement('dialog')
  dialog.id = 'address-space-view'
  dialog.className = 'decision-preview'
  dialog.setAttribute('aria-label', 'アドレス空間')
  dialog.innerHTML = '<header><strong>アドレス空間</strong><button data-as-reload>再読込</button><button data-close>閉じる</button></header>' +
    '<p role="status" data-as-status></p><div data-as-body></div>'
  document.body.append(dialog)
  const status = dialog.querySelector('[data-as-status]')
  const body = dialog.querySelector('[data-as-body]')
  let active = null
  let returnButton = null
  const returnToRow = (space, row) => {
    returnButton?.remove()
    const back = returnButton = document.createElement('button')
    back.dataset.addressReturn = ''
    back.textContent = 'アドレス空間の選択行へ戻る'
    document.body.append(back)
    back.onclick = async () => {
      back.remove()
      if (currentSnapshot() !== dialog.dataset.asVersion) return
      dialog.showModal()
      await load()
      const section = [...body.querySelectorAll('[data-space]')].find(el => el.dataset.space === space)
      const match = section && [...section.querySelectorAll('[data-row]')].find(el =>
        el.dataset.row === row.kind && (row.kind === 'overlap' ? el.dataset.rowIndex === row.id : el.dataset.id === row.id))
      if (match) { match.setAttribute('aria-current', 'true'); match.scrollIntoView?.({ block: 'nearest' }) }
    }
  }
  const load = async () => {
    active?.abort()
    const controller = active = new AbortController()
    const asked = currentSnapshot()
    status.textContent = '取得中…'
    dialog.dataset.asStale = 'true'
    try {
      const response = await request('/api/address-space/' + asked, { signal: controller.signal })
      if (!response.ok) throw new Error(response.status === 409 ? 'スナップショットを再読込してください' : '取得できません')
      const data = await response.json()
      if (controller.signal.aborted || asked !== currentSnapshot()) return
      if (!acceptAddressSpaceResponse(data, asked, snapshot.profileId).ok) throw new Error('版またはprofileが一致しない応答を破棄しました')
      dialog.dataset.asVersion = data.snapshotId
      dialog.dataset.asStale = 'false'
      status.textContent = data.status === 'ok' ? '取得済み (profile ' + data.profileId + ')' : '未判定: ' + (data.reason || '')
      renderAddressSpace(document, body, data, { current: asked, jump: (anchor, kind, row) => {
        if (asked !== currentSnapshot()) { status.textContent = '版が変わりました。再読込してください'; return }
        dialog.dataset.asJump = kind + ':' + anchor
        if (row) returnToRow(row.space, row)
        dialog.close()
        jump?.(anchor, kind)
      } })
    } catch (error) {
      if (error.name !== 'AbortError') { status.textContent = error.message; body.replaceChildren() }
    }
  }
  dialog.querySelector('[data-close]').onclick = () => dialog.close()
  dialog.querySelector('[data-as-reload]').onclick = load
  button.onclick = () => { dialog.showModal(); load() }
}
