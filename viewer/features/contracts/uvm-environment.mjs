// Presents the Core UVM environment view; never judges. Unknown/absent values show as 未判定, not as a value.
const UNDECIDED = '未判定'
const shown = (v) => (v === null || v === undefined || v === 'unknown' || v === '' ? UNDECIDED : String(v))

// Compare the existing run-manifest shape with static connect candidates.
// Imported observations remain unverified evidence, even when their paths match.
export function reconcileImportedConnections(manifest,view,runId){
  if(!manifest||!runId||manifest.runId!==runId||manifest.snapshotId!==view.snapshotId||
    manifest.profileId!==view.profileId||manifest.status==='not_run'||manifest.demo===true||
    !Array.isArray(manifest.connections)||manifest.connections.length>10000)
    throw Error('実行 ID / snapshot / profile または実行証跡が一致しません。')
  const candidates=view.static.connections||[], matched=new Set(), rows=[]
  const hit=(path,expr)=>typeof path==='string'&&typeof expr==='string'&&expr!==''&&
    (path===expr||path.endsWith('.'+expr))
  const byFrom=new Map()
  for(const c of candidates){
    if(!byFrom.has(c.fromPort))byFrom.set(c.fromPort,[])
    byFrom.get(c.fromPort).push(c)
  }
  const observed=manifest.connectionsObserved===true
  for(const connection of manifest.connections){
    if(!connection||typeof connection!=='object')throw Error('接続記録の形式が無効です。')
    const parts=typeof connection.from==='string'?connection.from.split('.'):[], matches=[]
    for(let i=0;i<Math.min(parts.length,64);i++){
      for(const c of byFrom.get(parts.slice(i).join('.'))||[])if(hit(connection.to,c.toPort))matches.push(c)
    }
    for(const c of matches)matched.add(c.id)
    rows.push({from:connection.from??null,to:connection.to??null,
      state:!observed||!connection.from||!connection.to?'unconfirmed':
        matches.length?'observed_with_candidates':'observed_only',
      candidates:matches.map(c=>({id:c.id,owner:c.owner,span:c.span}))})
  }
  for(const c of candidates)if(!matched.has(c.id))rows.push({from:c.fromPort,to:c.toPort??null,
    state:observed&&manifest.connectionsComplete===true?'not_in_complete_import':'static_candidate',
    candidates:[{id:c.id,owner:c.owner,span:c.span}]})
  return rows
}

export function acceptUvmEnvironmentResponse(result, snapshot, source) {
  if (!result || typeof result !== 'object' || result.state !== 'ready' || !result.static || !result.runtime ||
      !Array.isArray(result.static.tree) || !Array.isArray(result.runtime.components)) return { ok: false, reason: 'invalid' }
  if (result.snapshotId !== snapshot || (source && result.sourceId !== source)) return { ok: false, reason: 'version-mismatch' }
  return { ok: true }
}

const add = (doc, parent, tag, text, data = {}) => {
  const el = doc.createElement(tag)
  el.textContent = text
  Object.assign(el.dataset, data)
  parent.append(el)
  return el
}

function jumpButton(doc, parent, span, stale, jump) {
  const b = add(doc, parent, 'button', span ? '原文へ' : '原文: 根拠なし', { jump: 'source' })
  b.disabled = !span || stale
  b.onclick = () => { if (span && !stale) jump(span) }
}

function selectable(el, select) {
  el.setAttribute('role', 'button')
  el.tabIndex = 0
  el.onclick = select
  el.onkeydown = event => {
    if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); select() }
  }
}

function staticNodes(doc, parent, nodes, selected, onSelect, depth = 0) {
  for (const n of nodes) {
    const label = n.classId ? `${n.instanceName ?? '(top)'} : ${n.classId}` : `${shown(n.instanceName)} : ${n.declaredType ?? UNDECIDED}`
    const id = `${depth}:${n.classId ?? n.declaredType}:${n.instanceName ?? ''}:${n.span?.startLine ?? ''}`
    const el = add(doc, parent, 'div', label + (n.quality === 'static_candidate' ? ' (候補)' : n.quality === 'unknown' ? ` (${UNDECIDED})` : ` (${n.quality})`),
      { node: id, quality: n.quality, selected: String(selected === id) })
    el.style.marginInlineStart = `${depth * 1.25}em`
    selectable(el, () => onSelect({ id, node: n }))
    staticNodes(doc, parent, n.children || [], selected, onSelect, depth + 1)
  }
}

function runtimeNodes(doc, parent, components, selected, onSelect) {
  const paths = new Set(components.map(c => c.path))
  for (const c of [...components].sort((a, b) => a.path.localeCompare(b.path))) {
    const parts = c.path.split('.')
    let depth = 0
    for (let i = 1; i < parts.length; i++) if (paths.has(parts.slice(0, i).join('.'))) depth++
    const el = add(doc, parent, 'div', `${c.path} : ${shown(c.declaredClass)}${c.overridden ? ' → ' + shown(c.actualClass) : ''}`,
      { node: c.path, selected: String(selected === c.path) })
    el.style.marginInlineStart = `${depth * 1.25}em`
    selectable(el, () => onSelect({ id: c.path }))
  }
}

function connectionRow(doc, parent, c) {
  const unresolved = c.status === 'unresolved'
  const el = add(doc, parent, 'div', `${shown(c.fromPort)} → ${shown(c.toPort)} [${unresolved ? '未解決' : c.status ?? '静的候補'}]`,
    { row: 'connection', status: c.status ?? 'static_candidate' })
  for (const cand of c.candidates || []) {
    add(doc, el, 'div', `候補: ${cand.fromPort} → ${shown(cand.toPort)}`, { row: 'connection-candidate' })
  }
}

function detail(doc, host, selection, view, tab, stale, jump) {
  host.replaceChildren()
  if (!selection) { add(doc, host, 'p', 'componentを選択してください', { empty: 'true' }); return }
  if (tab === 'runtime') {
    const d = view.runtime.details?.[selection.id]
    if (!d) { add(doc, host, 'p', `${UNDECIDED}: 詳細なし`); return }
    add(doc, host, 'div', `宣言型: ${shown(d.declaredClass)}`, { field: 'declared' })
    add(doc, host, 'div', `実型: ${shown(d.actualClass)}`, { field: 'actual' })
    add(doc, host, 'div', `active/passive: ${shown(d.activeMode)}`, { field: 'mode' })
    add(doc, host, 'div', `phase: ${d.phases.length ? d.phases.map(p => p.name).join(',') : UNDECIDED}`, { field: 'phase' })
    add(doc, host, 'div', `接続状態: ${shown(d.connectionState)}`, { field: 'connection-state' })
    for (const c of d.connections) connectionRow(doc, host, c)
    add(doc, host, 'div', `関連checkpoint: ${d.checkpoints.length ? d.checkpoints.map(c => c.checkpointId).join(',') : UNDECIDED}`, { field: 'checkpoint' })
    jumpButton(doc, host, d.source ? { sourceId: view.sourceId, ...d.source } : null, stale, jump)
    return
  }
  const n = selection.node
  const cls = n.classId ? view.static.classes.find(c => c.id === n.classId) : null
  add(doc, host, 'div', `宣言型: ${cls ? cls.id : shown(n.declaredType)}`, { field: 'declared' })
  add(doc, host, 'div', `実型: ${UNDECIDED} (静的解析では確定しない)`, { field: 'actual' })
  add(doc, host, 'div', `phase: ${cls && cls.phases.length ? cls.phases.map(p => p.name).join(',') : UNDECIDED}`, { field: 'phase' })
  for (const c of view.static.connections.filter(c => cls && c.owner === cls.id)) {
    connectionRow(doc, host, { fromPort: c.fromPort, toPort: c.toPort })
  }
  add(doc, host, 'div', `関連checkpoint: ${UNDECIDED} (run選択が必要)`, { field: 'checkpoint' })
  jumpButton(doc, host, n.span || cls?.span ? { sourceId: view.sourceId, ...(n.span || cls.span) } : null, stale, jump)
}

import {pollAnalysis} from '../../components/analysis-poll.mjs'

function evidenceList(doc,host,title,items,view,stale,jump,describe){
  if(!items?.length)return
  const group=add(doc,host,'details','')
  add(doc,group,'summary',title+' · '+items.length+' 件')
  let offset=0
  const list=add(doc,group,'div',''),more=add(doc,group,'button','続きを表示')
  function page(){
    const end=Math.min(offset+30,items.length)
    for(;offset<end;offset++){
      const item=items[offset],row=add(doc,list,'div',describe(item))
      const span=item.span||item.source
      if(span)jumpButton(doc,row,{sourceId:view.sourceId,...span},stale,jump)
    }
    more.hidden=offset===items.length
  }
  group.ontoggle=()=>{if(group.open&&!offset)page()}
  more.onclick=page
}

export function renderUvmEnvironment(doc, host, view, state, { current, source, jump = () => {}, onSelect = () => {}, onTab = () => {}, onRun = () => {} }) {
  host.replaceChildren()
  const stale = !view || view.stale || view.snapshotId !== current || (source && view.sourceId !== source)
  const tabs = add(doc, host, 'div', '')
  for (const [key, label] of [['static', '静的'], ['runtime', '実行時']]) {
    const b = add(doc, tabs, 'button', label, { tab: key, active: String(state.tab === key) })
    b.onclick = () => onTab(key)
  }
  if (!view) return
  const pane = add(doc, host, 'div', '', { pane: state.tab })
  if (state.tab === 'runtime') {
    const input = add(doc, pane, 'input', '', { field: 'run' })
    input.placeholder = '登録 EvidenceRun ID'
    input.setAttribute('aria-label','登録 EvidenceRun ID')
    input.value = state.run || ''
    input.onchange = () => onRun(input.value)
    const registered=view.registeredRun
    if(registered){
      const evidence=add(doc,pane,'section','',{registeredRun:registered.id})
      add(doc,evidence,'strong',registered.id+' · '+registered.runId)
      add(doc,evidence,'p','登録証跡 · '+registered.provenance+' · '+registered.freshness+
        (view.runtime.status==='ok'?' · 接続は選択runのmanifestを表示します。':
          ' · 接続情報は未登録です。checkpoint 結果から接続を推定しません。'))
      for(const r of registered.results||[]){
        const row=add(doc,evidence,'div',r.patternId+' / '+r.checkpointId+' · '+r.status)
        if(r.span&&r.artifactId)jumpButton(doc,row,{sourceId:r.artifactId,...r.span},stale,jump)
      }
      if(registered.resultCount>registered.results.length)
        add(doc,evidence,'p','先頭 '+registered.results.length+' / '+registered.resultCount+' 件')
    }else if(state.run){
      add(doc,pane,'p','選択した ID に対応する登録 EvidenceRun はありません。')
    }
    const rt = view.runtime
    if (rt.status !== 'ok') {
      add(doc, pane, 'p', `${UNDECIDED}: ${rt.reason}`, { runtimeStatus: rt.status })
    } else {
      for (const pattern of (view.patternTraces || []).slice(0, 100)) {
        const section = add(doc, pane, 'section', '', { patternTrace: pattern.patternId })
        add(doc, section, 'strong', `${pattern.patternId} · ${pattern.status}（対応情報）`)
        for (const cp of pattern.checkpoints || []) {
          add(doc, section, 'div', `${cp.checkpointId} ← ${cp.stimulusRef} · ${cp.timing} · ${cp.status}` +
            (cp.bindings?.length ? ' · ' + cp.bindings.map(b => [b.path, b.role].filter(Boolean).join(' / ')).join(', ') : ''))
        }
      }
      runtimeNodes(doc, pane, rt.components, state.selected?.id, onSelect)
    }
  } else {
    if (view.status !== 'ok') add(doc, pane, 'p', `${UNDECIDED}: ${view.reason}`)
    staticNodes(doc, pane, view.static.tree, state.selected?.id, onSelect)
    for(const [role,label] of Object.entries({setup:'構成',stimulus:'刺激',observe:'観測',check:'判定',cover:'カバレッジ'}))
      evidenceList(doc,pane,label+'の構文候補',view.roleTraces?.[role],view,stale,jump,
        item=>[item.scope,item.name].filter(Boolean).join('.')+' · '+item.kind)
  }
  evidenceList(doc,pane,view.runtime.status==='ok'?'確認項目 · 実行 '+view.runtime.runId:'確認項目 · 実行証跡なし',
    view.staticCheckpoints,view,stale,jump,item=>[
      item.component,item.checkpoint,item.status,item.value,item.sampleTime,item.staticCalls?.join(', '),
      item.candidates?.join(', '),item.reason].filter(Boolean).join(' · '))
  detail(doc, add(doc, host, 'div', '', { panel: 'detail' }), state.selected, view, state.tab, stale, (span) => jump(span))
}

export function setupUvmEnvironment(button, { request, snapshot, sourceId, files=[], currentSnapshot = () => snapshot.snapshotId, jump }) {
  const dialog = document.createElement('dialog')
  dialog.id = 'uvm-environment-view'
  dialog.className = 'decision-preview'
  dialog.setAttribute('aria-label', 'UVM環境')
  dialog.innerHTML = '<header><strong>UVM環境</strong><button data-ue-reload>再読込</button><button data-close>閉じる</button></header>' +
    '<p role="status" data-ue-status></p><details><summary>実行接続証跡を比較</summary>'+
    '<p>実行時タブで run ID を指定してから、同じ版の manifest JSON を選択してください。読み込み結果は未検証です。</p>'+
    '<input type="file" accept=".json,application/json" data-ue-manifest><div data-ue-comparison></div></details><div data-ue-body></div>'
  document.body.append(dialog)
  const status = dialog.querySelector('[data-ue-status]')
  const body = dialog.querySelector('[data-ue-body]')
  const state = { tab: 'static', selected: null, run: '' }
  let view = null
  let active = null
  const manifestInput=dialog.querySelector('[data-ue-manifest]'), comparison=dialog.querySelector('[data-ue-comparison]')
  let imported=null,importTicket=0
  const sources=files.filter(f=>['uvm','test'].includes(f.artifactKind)&&/\.svh?$/i.test(f.path))
  if(sources.length){
    const bar=document.createElement('div')
    status.before(bar)
    const query=add(document,bar,'input',''),picker=add(document,bar,'select','')
    query.type='search';query.placeholder='パス・ID で検索'
    query.setAttribute('aria-label','検証ファイル検索')
    picker.setAttribute('aria-label','UVM 解析対象')
    const more=add(document,bar,'button','続きを表示'),current=add(document,bar,'p','')
    let cursor=0,term=''
    function populate(reset){
      if(reset){
        cursor=0;term=query.value.trim().toLowerCase()
        picker.replaceChildren(new Option('解析対象を選択',''))
      }
      let count=0
      while(cursor<sources.length&&count<60){
        const file=sources[cursor++]
        if(term&&!file.path.toLowerCase().includes(term)&&!file.id.toLowerCase().includes(term))continue
        picker.add(new Option(file.path+' · '+file.id,file.id));count++
      }
      more.hidden=cursor===sources.length
      current.textContent='解析対象 '+sourceId+' · 候補 '+(picker.options.length-1)+' 件'+(more.hidden?'':'（一部）')
      if([...picker.options].some(o=>o.value===sourceId))picker.value=sourceId
    }
    let searchTimer
    query.oninput=()=>{
      clearTimeout(searchTimer)
      picker.disabled=more.disabled=true
      searchTimer=setTimeout(()=>{populate(true);picker.disabled=more.disabled=false},120)
    }
    more.onclick=()=>populate(false)
    picker.onchange=()=>{
      if(!picker.value||picker.value===sourceId)return
      sourceId=picker.value;state.selected=null
      imported=null;importTicket++;manifestInput.value=''
      current.textContent='解析対象 '+sourceId
      void load()
    }
    populate(true)
  }
  function showComparison(){
    comparison.replaceChildren()
    if(!imported)return
    try{
      if(!view||view.snapshotId!==currentSnapshot())throw Error('表示版を再取得してください。')
      const rows=reconcileImportedConnections(imported,view,state.run)
      add(document,comparison,'p','読み込み証跡 · '+state.run+' · '+rows.length+' 接続（意味・実行結果は未確認）')
      const labels={unconfirmed:'実行時未確認',observed_with_candidates:'実行記録あり・静的候補あり',
        observed_only:'実行記録のみ',not_in_complete_import:'完全と宣言された記録に未掲載',static_candidate:'静的候補'}
      if(rows.length>500)add(document,comparison,'p','先頭500件を表示しています。')
      for(const row of rows.slice(0,500)){
        const line=add(document,comparison,'div',shown(row.from)+' → '+shown(row.to)+' · '+labels[row.state],{connectionState:row.state})
        for(const c of row.candidates)if(c.span)jumpButton(document,line,{sourceId,startLine:c.span.startLine,
          ...c.span},false,span=>{dialog.close();jump?.(span)})
      }
    }catch(error){add(document,comparison,'p',error.message)}
  }
  manifestInput.onchange=async()=>{
    const ticket=++importTicket,file=manifestInput.files[0];imported=null;comparison.replaceChildren()
    if(!file)return
    try{
      if(file.size>4*1024*1024)throw Error('manifest が大きすぎます。')
      const parsed=JSON.parse(await file.text())
      if(ticket!==importTicket)return
      imported=parsed;showComparison()
    }catch(error){if(ticket===importTicket){imported=null;add(document,comparison,'p',error.message)}}
  }
  const draw = () => renderUvmEnvironment(document, body, view, state, {
    current: currentSnapshot(), source: sourceId,
    jump: (span) => { dialog.dataset.ueJump = `${span.sourceId}:${span.startLine}`; dialog.close();jump?.(span) },
    onSelect: (s) => { state.selected = s; draw() },
    onTab: (t) => { state.tab = t; state.selected = null; draw() },
    onRun: (r) => { state.run = r.trim(); showComparison(); load() }
  })
  const load = async () => {
    active?.abort()
    const controller = active = new AbortController()
    const asked = currentSnapshot()
    const requestedSource=sourceId
    status.textContent = '取得中…'
    dialog.dataset.ueStale = 'true'
    view=null
    comparison.replaceChildren()
    body.replaceChildren()
    try {
      const query = state.run ? '?run=' + encodeURIComponent(state.run) : ''
      const data=await pollAnalysis(async signal=>{
        const response=await request(`/api/uvm-environment/${asked}/${requestedSource}${query}`,{signal})
        if(!response.ok)throw Error(response.status===409?'スナップショットを再読込してください':'取得できません')
        return response.json()
      },{signal:controller.signal,isCurrent:()=>asked===currentSnapshot()&&active===controller,
        onWait:()=>{status.textContent='UVM の構文を解析中…'}})
      if(!data||controller.signal.aborted||requestedSource!==sourceId)return
      if(data.state!=='ready')throw Error(data.message||'構文解析を完了できませんでした。')
      if(data.stale||data.profileId!==snapshot.profileId)throw Error('原文または構成が変わりました。再読込してください。')
      if (!acceptUvmEnvironmentResponse(data, asked, sourceId).ok) throw new Error('版が一致しない応答を破棄しました')
      view = data
      showComparison()
      dialog.dataset.ueVersion = data.snapshotId
      dialog.dataset.ueStale = 'false'
      status.textContent = data.status === 'ok' ? `取得済み (profile ${data.profileId})` : `${UNDECIDED}: ${data.reason || ''}`
      draw()
    } catch (error) {
      if (active===controller&&!controller.signal.aborted) { view = null; status.textContent = error.message; body.replaceChildren() }
    }
  }
  dialog.querySelector('[data-close]').onclick = () => dialog.close()
  dialog.querySelector('[data-ue-reload]').onclick = load
  dialog.addEventListener('close',()=>active?.abort())
  button.onclick = () => { dialog.showModal(); load() }
}
