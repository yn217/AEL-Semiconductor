// docs/42 §9.4: port combinations, pre/post memory, read responses and spec/macro/RTL verdicts side by side.
// Judgement stays in Core. Anything Core did not confirm is shown as 未判定, never as a value.
const LABEL = {match: '一致', mismatch: '不一致', stale: '版違い', unknown: '未判定', undefined_by_spec: '仕様上未定義', not_observed: '未観測'}
const BANK_STATUS = {accepted: '受付', rejected: '拒否', unknown: '未判定'}
const TIMING_POINT = {acceptCycle: '受付', presentCycle: '提示', consumeCycle: '消費'}
const LIFECYCLE_RULE = {constant: '定数', image: '指定イメージ', retain: '保持', unknown: '未判定'}
const ACCESS_ORDER = {suppress: 'アクセス抑止', after: '処理後にアクセス', none: 'アクセスなし'}

export function verdictState(status) {
  return Object.hasOwn(LABEL, status) ? status : 'unknown'
}

export function expectationText(expectation) {
  if (expectation && expectation.state === 'value') return String(expectation.value)
  if (expectation && expectation.state === 'undefined') return '仕様上未定義'
  return '未判定'
}

function el(doc, tag, attrs = {}, text) {
  const node = doc.createElement(tag)
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v)
  if (text !== undefined) node.textContent = text
  return node
}

function table(doc, name, head, rows) {
  const t = el(doc, 'table', {'data-table': name})
  t.append(el(doc, 'tr', {}, head.join(' | ')))
  for (const r of rows) t.append(r)
  return t
}

export function moveTargets(anchorId, anchors, links) {
  const byId = new Map(anchors.map(a => [a.id, a]))
  if (!byId.has(anchorId)) return []
  return links.filter(l => l.from === anchorId && byId.has(l.to)).map(l => byId.get(l.to))
}

export function renderMemoryContract(root, payload, context, onSelect, log = [], onMove = () => {}) {
  const doc = root.ownerDocument
  root.replaceChildren()
  root.dataset.snapshot = context.snapshot
  root.dataset.profile = context.profile
  if (!payload || payload.status !== 'available') {
    root.append(el(doc, 'small', {'data-status': payload?.status || 'unknown'}, 'メモリ契約 未判定' + (payload?.reason ? ': ' + payload.reason : '')))
    return log
  }
  payload.items.forEach((item, index) => {
    const box = el(doc, 'div', {'data-memory-item': String(index)})
    const stale = item.snapshot !== context.snapshot || (context.profile != null && item.profile !== context.profile)
    if (stale) {
      box.append(el(doc, 'small', {'data-state': 'stale'}, '版違いのため比較できません'))
    }
    for (const ref of stale ? [] : item.anchorRefs || []) {
      const open = el(doc, 'button', {type: 'button', 'data-anchor': ref}, '原文 ' + ref)
      open.onclick = () => onMove({id: ref})
      box.append(open)
    }
    if (!stale && item.lifecycleEvidence) {
      const life = item.lifecycleEvidence
      const event = life.event === 'initialize' ? '初期化' : 'リセット'
      const value = life.defaultValue == null ? '' : ` (${life.defaultValue})`
      box.append(el(doc, 'small', {'data-lifecycle': life.event},
        `${event} | ${LIFECYCLE_RULE[life.rule] || '未判定'}${value} | ${ACCESS_ORDER[life.accessOrder] || '未判定'}`))
    }
    if (!stale && item.bankArbitration) {
      const arbitration = item.bankArbitration
      box.append(table(doc, 'bank-arbitration', ['port', 'bank', '受付判定', '理由'], arbitration.requests.map(r =>
        el(doc, 'tr', {'data-port': String(r.port), 'data-state': Object.hasOwn(BANK_STATUS, r.status) ? r.status : 'unknown'},
          `${r.port} | ${r.bank ?? '未判定'} | ${BANK_STATUS[r.status] || '未判定'} | ${r.reason || '—'}`))))
      box.append(el(doc, 'small', {'data-bank-capacity': String(arbitration.capacityPerBank)},
        `バンク当たりの受付数: ${arbitration.capacityPerBank}`))
    }
    box.append(table(doc, 'ports', ['port組合せ', 'address関係'], item.portCombinations.map(c =>
      el(doc, 'tr', {'data-ports': c.portPair.join('+'), 'data-relation': c.addressRelation}, `${c.portPair.join('+')} | ${c.addressRelation === 'unknown' ? '未判定' : c.addressRelation}`))))
    box.append(table(doc, 'pre', ['pre address', 'value'], item.pre.map(p =>
      el(doc, 'tr', {'data-address': String(p.address)}, `${p.address} | ${p.value}`))))
    box.append(table(doc, 'post', ['post address', 'value'], item.post.map(p =>
      el(doc, 'tr', {'data-address': String(p.address), 'data-state': p.state}, `${p.address} | ${expectationText(p)}`))))
    box.append(table(doc, 'reads', ['read port', 'response'], item.reads.map(r =>
      el(doc, 'tr', {'data-port': String(r.port), 'data-state': r.state}, `${r.port} | ${expectationText(r)}`))))
    if (item.readTiming?.length) {
      const point = value => value == null ? '未判定' : String(value)
      box.append(table(doc, 'read-timing', ['read port', '受付', '提示', '消費'], item.readTiming.map(r =>
        el(doc, 'tr', {'data-port': String(r.port), 'data-timing-status': r.status},
          `${r.port} | ${point(r.acceptCycle)} | ${point(r.presentCycle)} | ${point(r.consumeCycle)} · ${r.status}`))))
    }
    if (item.timingRows?.length) {
      box.append(table(doc, 'timing-comparison', ['観測元', 'port', '時点', '照合'], item.timingRows.map(r => {
        const st = stale ? 'stale' : verdictState(r.status)
        const detail = st === 'match' || st === 'mismatch' ? ` (期待 ${r.expected} / 観測 ${r.observed})` : ''
        return el(doc, 'tr', {'data-port': String(r.port), 'data-point': r.point, 'data-state': st},
          `${r.source} | ${r.port} | ${TIMING_POINT[r.point] || '未判定'} | ${LABEL[st]}${detail}`)
      })))
    }
    for (const r of item.rows) {
      const st = stale ? 'stale' : verdictState(r.status)
      const row = el(doc, 'div', {'data-source': r.source, 'data-kind': r.kind, 'data-key': String(r.key), 'data-state': st},
        `${r.source} ${r.kind} ${r.key}: ${LABEL[st]}` + (st === 'match' || st === 'mismatch' ? ` (期待 ${expectationText(r.expected)} / 観測 ${r.observed})` : ''))
      const b = el(doc, 'button', {type: 'button', 'data-source': r.source}, '比較')
      b.disabled = stale
      b.onclick = () => {
        const selection = {item: index, source: r.source, kind: r.kind, key: r.key, snapshot: context.snapshot, profile: context.profile}
        log.push(selection)
        onSelect(selection)
      }
      row.append(b)
      box.append(row)
    }
    for (const ref of stale ? [] : item.anchorRefs || []) {
      for (const target of moveTargets(ref, context.anchors || [], context.links || [])) {
        const b = el(doc, 'button', {type: 'button', 'data-move': target.kind, 'data-from': ref, 'data-target': target.id}, `${ref} → ${target.kind} ${target.file}:${target.line}`)
        b.onclick = () => onMove(target)
        box.append(b)
      }
    }
    for (const n of item.notes) {
      const evidence = n.anchors?.length ? n.anchors.join(', ') : 'なし'
      box.append(el(doc, 'small', {'data-note': n.kind}, `${n.kind}: 仕様に記載なし (未判定) 根拠: ${evidence}`))
    }
    root.append(box)
  })
  return log
}
