// Local, read-only diagram overlays and draft timing annotations (docs/95 §8.3).
// External transports and canonical writes are deliberately outside this view.
export function timingDraft({signalId, domainId, cycle, value, series}) {
  if (typeof signalId !== 'string' || !signalId.trim() || typeof domainId !== 'string' || !domainId.trim() ||
      !/^\d+$/.test(String(cycle)) || !Number.isSafeInteger(Number(cycle)) ||
      !['expected', 'observed'].includes(series) || typeof value !== 'string' || !value.trim())
    throw Error('信号 ID、domain、非負整数 cycle、値、系列を指定してください。')
  return {signalId, domainId, cycle: Number(cycle), value, series}
}

export function diagramOverlay(mapped, requested) {
  const known = new Set(mapped), ids = [...new Set(requested)]
  return {highlights: ids.filter(id => known.has(id)), unsupported: ids.filter(id => !known.has(id))}
}

export function mountExternalViews(root, {request, getContext}) {
  const doc = root.ownerDocument
  const el = (tag, text = '') => { const node = doc.createElement(tag); node.textContent = text; return node }
  const input = (label, placeholder = '') => {
    const wrap = el('label', label + ' '), field = el('input'); field.placeholder = placeholder
    wrap.append(field); root.append(wrap); return field
  }
  const button = (label, fn) => { const b = el('button', label); b.type = 'button'; b.onclick = fn; root.append(b); return b }
  const status = el('p'), diagram = el('div'), timing = el('div')
  root.append(el('h3', '図・波形・MCP'), el('p', 'MCP は読取専用です。外部接続が停止してもローカルの図を閲覧できます。'))
  const diagramId = input('登録済み図 ID'), ids = input('強調する要素 ID', 'カンマ区切り')
  root.append(status, diagram)
  let drawing = null, disposed = false, serial = 0
  diagramId.addEventListener('input', () => { serial++ })
  async function json(path, options = {}) {
    const ctx = getContext()
    const response = await request(path, {...options, headers: {...options.headers, 'X-SAEL-Session': ctx.session || ''}})
    if (!response.ok) throw Error('取得できませんでした。')
    return response.json()
  }
  button('図を取得', async () => {
    const n = ++serial, ctx = getContext(), id = diagramId.value.trim()
    try {
      if (!id) throw Error('図 ID を指定してください。')
      const data = await json('/api/v1/diagram/' + ctx.snapshotId + '/' + encodeURIComponent(id))
      if (disposed || n !== serial || getContext().snapshotId !== ctx.snapshotId ||
          getContext().profileId !== ctx.profileId) return
      const parsed = new DOMParser().parseFromString(data.svg, 'image/svg+xml'), svg = parsed.documentElement
      if (svg.localName !== 'svg' || svg.namespaceURI !== 'http://www.w3.org/2000/svg') throw Error('図を解析できません。')
      diagram.replaceChildren()
      const shadow = diagram.shadowRoot || diagram.attachShadow({mode:'open'})
      const style = el('style', ':host {display:block; position:relative} svg {display:block; width:100%; height:auto} .overlay {position:absolute; inset:0; width:100%; height:100%; pointer-events:none}')
      shadow.replaceChildren(style, doc.importNode(svg, true))
      drawing = {shadow, mapped: data.stale ? [] : data.mapped, snapshot: ctx.snapshotId, profile: ctx.profileId}
      status.textContent = data.stale ? '旧版の図です。強調は利用できません。' : '図を表示しました。'
    } catch (error) { if (!disposed && n === serial) status.textContent = error.message }
  })
  button('別レイヤーで強調', () => {
    if (!drawing || drawing.snapshot !== getContext().snapshotId || drawing.profile !== getContext().profileId) {
      status.textContent = '現行版の図を取得してください。'; return
    }
    const overlay = diagramOverlay(drawing.mapped || [], ids.value.split(',').map(s => s.trim()).filter(Boolean))
    const ns = 'http://www.w3.org/2000/svg', shadow = drawing.shadow
    shadow.querySelector('.overlay')?.remove()
    const base = shadow.querySelector('svg'), layer = doc.createElementNS(ns, 'svg')
    layer.classList.add('overlay')
    layer.setAttribute('viewBox', base.getAttribute('viewBox'))
    layer.setAttribute('preserveAspectRatio', base.getAttribute('preserveAspectRatio') || 'xMidYMid meet')
    const nodes = new Map([...base.querySelectorAll('[id]')].map(node => [node.id, node]))
    for (const id of overlay.highlights) {
      const node = nodes.get(id)
      if (!node?.getBBox || !node.getScreenCTM() || !base.getScreenCTM()) continue
      const box = node.getBBox(), matrix = base.getScreenCTM().inverse().multiply(node.getScreenCTM())
      const rect = doc.createElementNS(ns, 'rect')
      for (const [key, val] of Object.entries({x:box.x, y:box.y, width:box.width, height:box.height,
        transform:`matrix(${matrix.a} ${matrix.b} ${matrix.c} ${matrix.d} ${matrix.e} ${matrix.f})`,
        fill:'#00aaff33', stroke:'#00aaff', 'stroke-width':2, 'vector-effect':'non-scaling-stroke'})) rect.setAttribute(key, val)
      layer.append(rect)
    }
    shadow.append(layer)
    status.textContent = '強調 ' + overlay.highlights.length + ' / 未対応 ' + (overlay.unsupported.join(', ') || 'なし')
  })
  root.append(el('h3', 'タイミング図の下書き'))
  const waveId = input('登録済み VCD ID'), domain = input('Domain ID'), signal = input('信号 ID'),
    first = input('開始 cycle'), last = input('終了 cycle'), value = input('期待値')
  const bindingLabel = el('label', '版固定の timing binding JSON '), binding = el('textarea')
  bindingLabel.append(binding); root.append(bindingLabel, timing)
  const drafts = []
  const current = ctx => getContext().snapshotId === ctx.snapshotId && getContext().profileId === ctx.profileId
  for (const field of [waveId, domain, signal, first, last, binding])
    field.addEventListener('input', () => { serial++ })
  button('期待値を下書きに追加', () => {
    try {
      const ctx = getContext()
      if (!ctx.snapshotId || !ctx.profileId) throw Error('現行の snapshot と profile が必要です。')
      const draft = timingDraft({signalId: signal.value.trim(), domainId: domain.value.trim(), cycle: first.value, value:value.value, series:'expected'})
      drafts.push({...draft, snapshotId:ctx.snapshotId, profileId:ctx.profileId})
      const row = el('p', '期待 · ' + draft.domainId + ' / ' + draft.signalId + ' cycle ' + draft.cycle + ' = ' + draft.value + ' ')
      const remove = el('button', '削除'); remove.type = 'button'
      const stored = drafts[drafts.length - 1]
      remove.onclick = () => { const i = drafts.indexOf(stored); if (i >= 0) drafts.splice(i, 1); row.remove() }
      row.append(remove); timing.append(row)
    } catch (error) { status.textContent = error.message }
  })
  button('実測波形を照合取得', async () => {
    const n = ++serial, ctx = getContext()
    try {
      const b = JSON.parse(binding.value)
      const req = {timingId:b.timingId, revision:b.sourceRevision, contentHash:b.contentHash,
        signalIds:[signal.value.trim()], domainId:domain.value.trim(), cycleStart:Number(first.value), cycleEnd:Number(last.value)}
      if (!waveId.value.trim() || !first.value || !last.value) throw Error('VCD と cycle 範囲を指定してください。')
      if (!/^\d+$/.test(first.value) || !/^\d+$/.test(last.value) ||
          !Number.isSafeInteger(req.cycleStart) || !Number.isSafeInteger(req.cycleEnd) ||
          req.cycleEnd < req.cycleStart || !req.domainId || !req.signalIds[0])
        throw Error('信号、domain、有効な cycle 範囲を指定してください。')
      const result = await json('/api/v1/waveform/timing-binding', {method:'POST', headers:{'Content-Type':'application/json'},
        body:JSON.stringify({snapshotId:ctx.snapshotId, artifactId:waveId.value.trim(), binding:b, request:req})})
      if (disposed || n !== serial || !current(ctx)) return
      if (result.status !== 'ok') { status.textContent = '取得状態 ' + (result.status || result.state); return }
      const q = new URLSearchParams({signals:result.signals.map(s => s.waveSignalId).join(','), start:result.start, end:result.end})
      const wave = await json('/api/v1/waveform/' + ctx.snapshotId + '/' + encodeURIComponent(waveId.value.trim()) + '?' + q)
      if (disposed || n !== serial || !current(ctx)) return
      if (wave.state !== 'ready') { status.textContent = '波形索引 ' + wave.state; return }
      for (const row of wave.signals || []) timing.append(el('p', '実測 · ' + result.domainId + ' / ' + row.name +
        ' · tick ' + result.start + '–' + result.end + ' · ' + JSON.stringify(row.changes)))
      status.textContent = '実測を表示しました。期待値との合否は未判定です。'
    } catch (error) { if (!disposed && n === serial) status.textContent = error.message }
  })
  return {dispose() { disposed = true; serial++; root.replaceChildren() }}
}
