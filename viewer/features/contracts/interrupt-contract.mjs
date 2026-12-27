// docs/45 §9.2: Core judges interrupt rules; this view only shows them. A rule or finding Core did not confirm is 未判定, never a value.
const STATE = {defined: '確定', resolved: '確定', unknown: '未判定', stale: '版違い'}
const COMPARISON = {match: '一致', mismatch: '不一致', unknown: '未判定', no_expectation: '期待なし'}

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

export function routeText(row) {
  const end = (ref, label) => (ref ? ref.id : `${label} 未解決`)
  const csr = row.csr ? row.csr.id : row.csrDeclared ? 'CSR 未解決' : 'CSR 未宣言'
  return `${row.route?.id ?? '?'}: ${end(row.source, '発生源')} → ${csr} → ${end(row.destination, '通知先')}`
}

export function routeAnchors(row) {
  return [row.route, row.source, row.csr, row.destination].filter(Boolean).map(x => x.anchorRef).filter(Boolean)
}

function valueText(value) {
  return value === 'unknown' ? STATE.unknown : String(value)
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
  const select = selection => {
    log.push(selection)
    onSelect(selection)
  }
  payload.items.forEach((item, index) => {
    const stale = item.snapshot !== context.snapshot || item.profile !== context.profile
    const box = el(doc, 'div', {'data-interrupt-item': String(item.id)})
    for (const rule of item.rules || []) {
      const state = ruleState(rule, item, context)
      const row = el(doc, 'div', {'data-rule': String(rule.rule), 'data-state': state}, `${ruleText(rule, state)} [${evidenceText(rule.sourceAnchorRefs)}]`)
      const b = el(doc, 'button', {type: 'button', 'data-rule': String(rule.rule)}, '根拠')
      b.disabled = stale || !(rule.sourceAnchorRefs || []).length
      b.onclick = () => select({item: index, id: item.id, rule: rule.rule, anchors: rule.sourceAnchorRefs || [], snapshot: context.snapshot, profile: context.profile})
      row.append(b)
      box.append(row)
    }
    const routes = item.routes || []
    if (!routes.length) box.append(el(doc, 'small', {'data-route-status': 'unknown'}, '発生源→CSR→通知先 未判定'))
    for (const route of routes) {
      const state = stale ? 'stale' : route.status === 'resolved' ? 'resolved' : 'unknown'
      const anchors = routeAnchors(route)
      const row = el(doc, 'div', {'data-route': String(route.route?.id ?? ''), 'data-state': state}, `${routeText(route)} ${STATE[state]} [${evidenceText(anchors)}]`)
      const b = el(doc, 'button', {type: 'button', 'data-route': String(route.route?.id ?? '')}, '根拠')
      b.disabled = stale || !anchors.length
      b.onclick = () => select({item: index, id: item.id, route: route.route?.id, anchors, snapshot: context.snapshot, profile: context.profile})
      row.append(b)
      box.append(row)
    }
    const trace = item.trace || []
    if (!trace.length) box.append(el(doc, 'small', {'data-trace-status': 'unknown'}, 'イベント表 未判定'))
    else {
      const table = el(doc, 'table', {'data-trace': String(item.id)})
      const header = el(doc, 'tr')
      for (const title of ['サイクル', 'event', 'pending', '期待pending', 'pending判定', 'IRQ', '期待IRQ', 'IRQ判定', '原文'])
        header.append(el(doc, 'th', {}, title))
      table.append(header)
      trace.forEach(cycle => {
        const verdicts = Object.values(cycle.comparison)
        const state = stale ? 'stale' : verdicts.includes('mismatch') ? 'mismatch' : verdicts.includes('unknown') ? 'unknown' : 'match'
        const judge = key => (stale ? STATE.stale : COMPARISON[cycle.comparison[key]])
        const tr = el(doc, 'tr', {'data-cycle': String(cycle.cycle), 'data-state': state})
        const expected = key => (key in cycle.expected ? valueText(cycle.expected[key]) : COMPARISON.no_expectation)
        for (const text of [cycle.cycle, valueText(cycle.rawEvent), valueText(cycle.observed.pending), expected('pending'), judge('pending'),
          valueText(cycle.observed.irq), expected('irq'), judge('irq')])
          tr.append(el(doc, 'td', {}, String(text)))
        const td = el(doc, 'td')
        const b = el(doc, 'button', {type: 'button', 'data-cycle': String(cycle.cycle)}, '原文')
        b.disabled = stale || !(cycle.sourceAnchorRefs || []).length
        b.onclick = () => select({item: index, id: item.id, cycle: cycle.cycle, anchors: cycle.sourceAnchorRefs || [], snapshot: context.snapshot, profile: context.profile})
        td.append(b)
        tr.append(td)
        table.append(tr)
      })
      box.append(table)
    }
    for (const f of item.findings || []) {
      const row=el(doc, 'small', {'data-finding': String(f.code), 'data-state': stale ? 'stale' : f.status === 'unknown' ? 'unknown' : 'finding'},
        `${f.code}${stale ? ' (版違い)' : f.status === 'unknown' ? ' (未判定)' : ''} [${evidenceText(f.sourceAnchorRefs)}]`)
      const link=el(doc,'button',{type:'button'},'根拠')
      link.disabled=stale||!(f.sourceAnchorRefs||[]).length
      link.onclick=()=>select({item:index,id:item.id,finding:f.code,anchors:f.sourceAnchorRefs||[],snapshot:context.snapshot,profile:context.profile})
      row.append(link);box.append(row)
    }
    root.append(box)
  })
  return log
}
