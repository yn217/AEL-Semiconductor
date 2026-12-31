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
  return value == null || value === 'unknown' ? STATE.unknown : String(value)
}

function el(doc, tag, attrs = {}, text) {
  const node = doc.createElement(tag)
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v)
  if (text !== undefined) node.textContent = text
  return node
}

// Draw only observed binary values. Unknown samples break the waveform.
export function interruptWavePaths(trace, limit = 256) {
  const samples = (trace || []).slice(0, limit)
  return ['rawEvent', 'mask', 'ack', 'pending', 'irq'].map(key => {
    let path = '', previous = null
    samples.forEach((sample, index) => {
      const value = key === 'rawEvent' ? sample.rawEvent : sample.observed?.[key]
      if (value !== 0 && value !== 1) { previous = null; return }
      const x = index * 20, y = value === 1 ? 4 : 16
      path += previous === null ? `M${x} ${y}h20` : `V${y}h20`
      previous = value
    })
    return {key, path}
  })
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
      if (!stale) {
        const ns = 'http://www.w3.org/2000/svg'
        const svg = doc.createElementNS(ns, 'svg')
        svg.setAttribute('viewBox', `0 0 ${Math.max(20, Math.min(trace.length, 256) * 20) + 70} 120`)
        svg.setAttribute('aria-label', '割込みイベント波形')
        svg.style.cssText = 'width:100%;max-height:220px'
        interruptWavePaths(trace).forEach(({key, path}, index) => {
          const label = doc.createElementNS(ns, 'text')
          label.setAttribute('x', '0'); label.setAttribute('y', String(index * 24 + 14))
          label.setAttribute('font-size', '10'); label.setAttribute('fill', 'currentColor'); label.textContent = key
          const line = doc.createElementNS(ns, 'path')
          line.setAttribute('d', path); line.setAttribute('transform', `translate(70 ${index * 24})`)
          line.setAttribute('fill', 'none'); line.setAttribute('stroke', '#3889bf'); line.setAttribute('stroke-width', '1.5')
          svg.append(label, line)
        })
        box.append(svg)
      }
      const table = el(doc, 'table', {'data-trace': String(item.id)})
      const header = el(doc, 'tr')
      for (const title of ['サイクル', 'event', 'mask', 'ack', 'モデルpending', '期待pending', 'pending判定', 'モデルIRQ', '期待IRQ', 'IRQ判定', '原文'])
        header.append(el(doc, 'th', {}, title))
      table.append(header)
      trace.forEach(cycle => {
        const verdicts = Object.values(cycle.comparison)
        const state = stale ? 'stale' : verdicts.includes('mismatch') ? 'mismatch' : verdicts.includes('unknown') ? 'unknown'
          : verdicts.includes('match') ? 'match' : 'unknown'
        const judge = key => (stale ? STATE.stale : COMPARISON[cycle.comparison[key]])
        const tr = el(doc, 'tr', {'data-cycle': String(cycle.cycle), 'data-state': state})
        const expected = key => (key in cycle.expected ? valueText(cycle.expected[key]) : COMPARISON.no_expectation)
        for (const text of [cycle.cycle, valueText(cycle.rawEvent), valueText(cycle.observed.mask), valueText(cycle.observed.ack),
          valueText(cycle.observed.pending), expected('pending'), judge('pending'),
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

export function setupInterruptContract(button, {request, snapshot, onAnchor}) {
  const dialog = document.createElement('dialog')
  dialog.className = 'decision-preview'
  dialog.setAttribute('aria-label', '割込み契約')
  dialog.innerHTML = '<header><strong>割込み契約</strong><button data-close>閉じる</button></header>' +
    '<p role="status" data-status></p><div data-links></div><div data-host></div>'
  document.body.append(dialog)
  const $ = selector => dialog.querySelector(selector)
  let active = null
  $('[data-close]').onclick = () => dialog.close()
  dialog.onclose = () => { active?.abort(); active = null }
  button.onclick = async () => {
    active?.abort()
    const controller = active = new AbortController()
    dialog.showModal()
    $('[data-host]').replaceChildren(); $('[data-links]').replaceChildren()
    $('[data-status]').textContent = '取得中…'
    try {
      const response = await request('/api/v1/interrupt-contract/analysis?' + new URLSearchParams({snapshot: snapshot.snapshotId}),
        {signal: controller.signal, headers: {'X-SAEL-Session': snapshot.session || ''}})
      if (!response.ok) throw Error(response.status === 409 ? '版を再読込してください' : '取得できません')
      const result = await response.json()
      if (controller.signal.aborted) return
      if (result.snapshotId !== snapshot.snapshotId || (result.data?.status === 'available' && result.data.profile !== snapshot.profileId))
        throw Error('版またはprofileが一致しません')
      $('[data-status]').textContent = ''
      renderInterruptContract($('[data-host]'), result.data, {snapshot: snapshot.snapshotId, profile: snapshot.profileId}, selection => {
        const links = $('[data-links]')
        links.replaceChildren()
        for (const id of new Set(selection.anchors || [])) {
          const link = document.createElement('button')
          link.textContent = '原文 ' + id
          link.onclick = () => { dialog.close(); onAnchor?.(id) }
          links.append(link)
        }
      })
    } catch (error) {
      if (!controller.signal.aborted) $('[data-status]').textContent = error.message
    }
  }
}
