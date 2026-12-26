// docs/39 §7.4: connection list -> both-end spec/RTL/SVA comparison entry points.
// Judgement stays in Core. Anything Core did not confirm is shown as 未判定, never as a value.
const CONFIRMED = new Set(['ok', 'mismatch', 'compatible', 'incompatible'])
const SIDES = ['spec', 'rtl', 'sva']
const LABEL = {ok: '適合', compatible: '適合', mismatch: '不適合', incompatible: '不適合', stale: '版違い', unknown: '未判定'}

export function judgmentState(value, itemContext, context) {
  if (itemContext && (itemContext.snapshot !== context.snapshot || itemContext.profile !== context.profile)) return 'stale'
  return CONFIRMED.has(value) ? value : 'unknown'
}

export function comparisonPaths(item) {
  const side = item.sides || {}
  const hasRtl = (item.endpoints || []).some(e => e.artifactId)
  return SIDES.map(role => {
    const available = role === 'rtl' ? side.rtl === 'available' && hasRtl : side[role] === 'available'
    return {role, missing: !available}
  })
}

function el(doc, tag, attrs = {}, text) {
  const node = doc.createElement(tag)
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v)
  if (text !== undefined) node.textContent = text
  return node
}

export function renderInterfaceContract(root, payload, context, onSelect, log = []) {
  const doc = root.ownerDocument
  root.replaceChildren()
  root.dataset.snapshot = context.snapshot
  root.dataset.profile = context.profile
  if (!payload || payload.status !== 'available') {
    root.append(el(doc, 'small', {'data-status': payload?.status || 'unknown'}, '接続一覧 未判定'))
    return log
  }
  if (payload.complete === false) root.append(el(doc, 'small', {'data-incomplete': '1'}, '一部の接続を処理していません'))
  for (const item of payload.items || []) {
    const row = el(doc, 'div', {'data-connection': item.id})
    row.append(el(doc, 'span', {}, item.id))
    for (const key of ['direction', 'compatibility']) {
      const state = judgmentState(item[key], item.context, context)
      row.append(el(doc, 'span', {'data-field': key, 'data-state': state}, `${key}: ${LABEL[state]}`))
    }
    for (const p of comparisonPaths(item)) {
      const b = el(doc, 'button', {type: 'button', 'data-role': p.role}, p.role)
      if (p.missing) { b.disabled = true; b.dataset.missing = '1'; b.title = '根拠なし' }
      else b.onclick = () => {
        const selection = {connectionId: item.id, role: p.role, snapshot: context.snapshot, profile: context.profile,
          endpoints: item.endpoints.map(e => ({instance: e.instance, port: e.port, artifactId: e.artifactId}))}
        log.push(selection)
        onSelect(selection)
        if (p.role === 'rtl' && selection.endpoints.length > 1) {
          row.querySelector('[data-endpoints]')?.remove()
          const endpoints = el(doc, 'div', {'data-endpoints': '1', 'aria-label': '接続両端の RTL'})
          for (const endpoint of selection.endpoints) {
            const open = el(doc, 'button', {type: 'button', 'data-endpoint': endpoint.instance + '.' + endpoint.port},
              endpoint.instance + '.' + endpoint.port)
            if (!endpoint.artifactId) { open.disabled = true; open.title = 'RTL 根拠なし' }
            else open.onclick = () => {
              const chosen = {...selection, endpoint}
              log.push(chosen)
              onSelect(chosen)
            }
            endpoints.append(open)
          }
          row.append(endpoints)
        }
      }
      row.append(b)
    }
    root.append(row)
  }
  return log
}
