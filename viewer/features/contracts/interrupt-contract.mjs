// docs/45 §9.2: Core judges interrupt rules; this view only shows them. A rule or finding Core did not confirm is 未判定, never a value.
const STATE = {defined: '確定', unknown: '未判定', stale: '版違い'}

export function ruleState(rule, item, context) {
  if (item && (item.snapshot !== context.snapshot || item.profile !== context.profile)) return 'stale'
  return rule && rule.state === 'defined' ? 'defined' : 'unknown'
}

export function ruleText(rule, state) {
  const name = rule?.rule ?? '?'
  return state === 'defined' ? `${name}: ${rule.value}` : `${name}: ${STATE[state]}`
}

export function evidenceText(refs) {
  return Array.isArray(refs) && refs.length ? refs.join(', ') : '根拠なし'
}

function el(doc, tag, attrs = {}, text) {
  const node = doc.createElement(tag)
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v)
  if (text !== undefined) node.textContent = text
  return node
}

export function renderInterruptContract(root, payload, context, onSelect, log = []) {
  const doc = root.ownerDocument
  root.replaceChildren()
  root.dataset.snapshot = context.snapshot
  root.dataset.profile = context.profile
  if (!payload || payload.status !== 'available') {
    root.append(el(doc, 'small', {'data-status': payload?.status || 'unknown'}, '割込み契約 未判定' + (payload?.reason ? ': ' + payload.reason : '')))
    return log
  }
  payload.items.forEach((item, index) => {
    const box = el(doc, 'div', {'data-interrupt-item': String(item.id)})
    for (const rule of item.rules || []) {
      const state = ruleState(rule, item, context)
      const row = el(doc, 'div', {'data-rule': String(rule.rule), 'data-state': state}, `${ruleText(rule, state)} [${evidenceText(rule.sourceAnchorRefs)}]`)
      const b = el(doc, 'button', {type: 'button', 'data-rule': String(rule.rule)}, '根拠')
      b.onclick = () => {
        const selection = {item: index, id: item.id, rule: rule.rule, anchors: rule.sourceAnchorRefs || [], snapshot: context.snapshot, profile: context.profile}
        log.push(selection)
        onSelect(selection)
      }
      row.append(b)
      box.append(row)
    }
    for (const f of item.findings || []) {
      const stale = item.snapshot !== context.snapshot || item.profile !== context.profile
      box.append(el(doc, 'small', {'data-finding': String(f.code), 'data-state': stale ? 'stale' : f.status === 'unknown' ? 'unknown' : 'finding'},
        `${f.code}${stale ? ' (版違い)' : f.status === 'unknown' ? ' (未判定)' : ''} [${evidenceText(f.sourceAnchorRefs)}]`))
    }
    root.append(box)
  })
  return log
}
