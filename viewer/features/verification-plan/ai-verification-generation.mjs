// Workbench view model for AI verification generation (docs/81 §7.4).
// Missing facts stay 'unknown'; nothing is inferred or defaulted.
export const UNKNOWN = 'unknown'
const FAILED = new Set(['blocked', 'failed', 'needs_input'])
const present = v => Array.isArray(v) ? v.length > 0 : v !== undefined && v !== null && v !== ''
const show = v => present(v) ? (Array.isArray(v) ? v.map(show).join(', ') :
  typeof v === 'object' ? JSON.stringify(v) : String(v)) : UNKNOWN

export function keyOf(k) {
  if (!k || !present(k.obligationId) || !present(k.profileId) || !present(k.viewpointVersion)) return null
  return JSON.stringify([k.obligationId, k.profileId, k.caseId ?? null, k.expectationId ?? null, k.viewpointVersion])
}

// Reason a result cannot count as processed, or null when it is a valid candidate.
function rejection(c, ctx) {
  if (c.snapshotId !== ctx.snapshotId) return ['stale', 'snapshot mismatch']
  if (FAILED.has(c.status)) return [c.status, c.reason || UNKNOWN]
  if (!present(c.stimulus)) return ['queued', 'stimulus missing']
  if (!['approved_spec', 'derived_candidate', 'TBD'].includes(c.expectedOrigin)) return ['incomplete', 'expectedOrigin unknown']
  if (c.expectedOrigin === 'TBD') return ['needs_input', 'expectation TBD']
  if (!present(c.expected) && c.expectedOrigin !== 'TBD') return ['incomplete', 'expected missing']
  if (!present(c.observables)) return ['incomplete', 'observables missing']
  if (!present(c.sourceAnchorRefs)) return ['incomplete', 'evidence missing']
  return null
}

export function buildRows(targets, results, ctx) {
  const byKey = new Map()
  for (const r of results || []) {
    const k = keyOf(r.targetKey)
    if (k) byKey.set(k, byKey.has(k) ? {snapshotId: ctx.snapshotId, status: 'blocked',
      reason: 'duplicate response for target'} : r)
  }
  return (targets || []).map(t => {
    const key = keyOf(t.targetKey)
    const c = key && byKey.get(key)
    const row = {key, viewpoint: show(t.viewpoint), specAnchors: t.specAnchors || [], requirementAnchors: t.requirementAnchors || [], spec: show(t.specText),
      preconditions: UNKNOWN, stimulus: UNKNOWN, expected: UNKNOWN, timing: UNKNOWN, observables: UNKNOWN,
      evidence: UNKNOWN, duplicate: UNKNOWN, reason: '', refutation: UNKNOWN, state: 'queued', processed: false}
    if (!key) return {...row, state: 'needs_input', reason: 'targetKey incomplete'}
    if (t.targetKey.viewpointVersion !== ctx.viewpointVersion || t.targetKey.profileId !== ctx.profileId)
      return {...row, state: 'stale', reason: 'profile or viewpoint version mismatch'}
    if (!c) return {...row, state: t.state && t.state !== 'generatable' ? t.state : 'queued',
      reason: t.reason || 'no response'}
    if (c.snapshotId !== ctx.snapshotId) return {...row, state: 'stale', reason: 'snapshot mismatch'}
    const candidate = c.candidates?.[0]
    if (!candidate && ['queued','running','blocked','failed','stale','canceled'].includes(c.status))
      return {...row, state:c.status === 'running' ? 'in_flight' : c.status, reason:c.reason || 'no candidate'}
    const value = candidate ? {...candidate, snapshotId:c.snapshotId} : c
    const bad = rejection(value, ctx)
    Object.assign(row, {
      preconditions: show(value.preconditions), stimulus: show(value.stimulus),
      timing: show(value.timing || value.expected?.map?.(o=>o?.timing).filter(Boolean)),
      expected: value.expectedOrigin === 'TBD' ? 'TBD' : show(value.expected), observables: show(value.observables),
      evidence: show(value.sourceAnchorRefs), duplicate: show(value.duplicateOf), refutation: show(value.refutation),
      candidates:c.candidates || [], method:show(value.method), limitations:show(value.limitations),
      rationale:show(value.detectionRationale), origin:show(value.expectedOrigin)})
    if (bad) return {...row, state: bad[0], reason: bad[1]}
    if (!present(value.refutation)) return {...row, state: 'review_pending', reason: 'refutation missing'}
    return {...row, state: c.status === 'needs_review' ? 'needs_review' : 'processed', processed: true}
  })
}

export function applyFilter(rows, f = {}) {
  return rows.filter(r => (!f.state || r.state === f.state) && (!f.viewpoint || r.viewpoint === f.viewpoint))
}

// Moves to the next unprocessed row within the filter; selection/filter are untouched when none remains.
export function nextUnprocessed(rows, state) {
  const list = applyFilter(rows, state.filter)
  const at = list.findIndex(r => r.key === state.selected)
  for (let i = at + 1; i < list.length; i++)
    if (!list[i].processed) return {...state, selected: list[i].key, boundary: false}
  return {...state, boundary: true}
}

const esc = s => String(s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]))
const COLS = ['viewpoint', 'preconditions', 'stimulus', 'expected', 'timing', 'observables', 'evidence', 'duplicate', 'reason']

// Wires list selection, filter and "next unprocessed" to the DOM; every operation is appended to root.__log.
export function mountGenerationView(root, rows, init = {}) {
  const {onSource, onSelect, onNextPage, ...initial} = init
  let state = {filter: {}, selected: null, boundary: false, ...initial}
  const log = root.__log = []
  const viewpoints = [...new Set(rows.map(r => r.viewpoint))]
  const states = [...new Set(rows.map(r => r.state))]
  const draw = () => {
    const controls = '<div data-zone="controls">' +
      viewpoints.map(v => `<button data-action="filter" data-viewpoint="${esc(v)}">${esc(v)}</button>`).join('') +
      states.map(v => `<button data-action="state-filter" data-state="${esc(v)}">${esc(v)}</button>`).join('') +
      '<button data-action="clear-filter">all</button><button data-action="next">next unprocessed</button></div>'
    root.innerHTML = controls + renderHtml(rows, state)
    root.dataset.selected = state.selected ?? ''
    root.dataset.filter = state.filter.viewpoint ?? ''
    root.dataset.boundary = String(!!state.boundary)
  }
  root.addEventListener('click', e => {
    const el = e.target.closest ? e.target.closest('[data-action],tr[data-key]') : null
    if (!el) return
    const a = el.dataset.action
    if (a === 'source') {
      if (typeof onSource === 'function') onSource(el.dataset.anchor, state.selected)
      return
    }
    if (a === 'next') {
      state = nextUnprocessed(rows, state)
      if (state.boundary && typeof onNextPage === 'function') { onNextPage(state); return }
    }
    else if (a === 'filter') state = {...state, filter: {...state.filter, viewpoint: el.dataset.viewpoint}, boundary: false}
    else if (a === 'state-filter') state = {...state, filter: {...state.filter, state: el.dataset.state}, boundary: false}
    else if (a === 'clear-filter') state = {...state, filter: {}, boundary: false}
    else if (el.dataset.key) state = {...state, selected: el.dataset.key, boundary: false}
    else return
    if (['filter','state-filter','clear-filter'].includes(a)) {
      const visible = applyFilter(rows, state.filter)
      if (!visible.some(r => r.key === state.selected)) state = {...state, selected: visible[0]?.key ?? null}
    }
    log.push({op: a || 'select', selected: state.selected, filter: state.filter, boundary: !!state.boundary})
    if (typeof onSelect === 'function' && state.selected) onSelect(state.selected)
    draw()
  })
  draw()
  return () => state
}

export function renderHtml(rows, state) {
  const list = applyFilter(rows, state.filter)
  const sel = rows.find(r => r.key === state.selected)
  const head = COLS.map(c => `<th>${c}</th>`).join('')
  const body = list.map(r => `<tr data-key="${esc(r.key)}" data-state="${r.state}"${r.key === state.selected ? ' aria-selected="true"' : ''}>` +
    COLS.map(c => `<td data-col="${c}">${esc(r[c])}</td>`).join('') + '</tr>').join('')
  const anchors = (sel?.specAnchors || []).map(a =>
    `<button data-action="source" data-anchor="${esc(a)}">${esc(a)}</button>`).join('')
  const contextAnchors = (sel?.requirementAnchors || []).filter(a=>!(sel?.specAnchors || []).includes(a)).map(a=>
    `<button data-action="source" data-anchor="${esc(a)}">要求原文 · ${esc(a)}</button>`).join('')
  const details = sel ? ['preconditions','stimulus','expected','origin','timing','observables','method','limitations','rationale','evidence','duplicate','reason']
    .map(k=>`<dt>${esc(k)}</dt><dd>${esc(sel[k] ?? UNKNOWN)}</dd>`).join('') : ''
  return `<table data-zone="list"><tr>${head}</tr>${body}</table>` +
    `<div data-generation-compare style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(24rem,100%),1fr));gap:1rem"> ` +
    `<section data-zone="spec"><h3>仕様</h3>${sel ? esc(sel.spec) : ''} ${anchors}${contextAnchors}</section>` +
    `<section data-zone="pattern"><h3>生成パタン</h3><dl>${details}</dl></section></div>` +
    `<section data-zone="refutation"><h3>独立レビュー</h3>${sel ? esc(sel.refutation) : ''}</section>` +
    (sel?.candidates?.length ? `<section data-zone="candidates"><h3>候補一覧</h3>${sel.candidates.map((c,i)=>
      `<details><summary>候補 ${i+1} · ${esc(show(c.method))}</summary><pre>${esc(JSON.stringify(c,null,2))}</pre></details>`).join('')}</section>` : '') +
    (sel?.evidence && sel.evidence !== UNKNOWN ? `<div>${(sel.candidates?.[0]?.sourceAnchorRefs || []).map(a=>
      `<button data-action="source" data-anchor="${esc(a)}">${esc(a)}</button>`).join('')}</div>` : '')
}

// Connect the view to the paged, read-only Core projection. Page changes retain
// the active filter and each page's selection. A next-unprocessed search can
// cross page boundaries without treating an empty page as completion.
export function setupGenerationWorkbench(button, {snapshot, getRequirement, openAnchor, request=fetch}) {
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview'
  dialog.innerHTML='<header><strong>AI検証項目</strong><button data-close>閉じる</button></header>'+
    '<p role="status"></p><div data-generation-root></div><footer><button data-prev>前へ</button><button data-next>次へ</button></footer>'
  document.body.append(dialog)
  const status=dialog.querySelector('[role=status]'), host=dialog.querySelector('[data-generation-root]')
  const prev=dialog.querySelector('[data-prev]'),next=dialog.querySelector('[data-next]')
  let owner=null,contextKey=null,offset=0,ticket=0,viewState={filter:{},selected:null},currentView=null
  const selections=new Map()
  const remember=()=>{
    if(currentView){viewState=currentView();selections.set(offset,viewState.selected)}
  }
  async function read(at){
    const ctx=snapshot()
    const q=new URLSearchParams({snapshot:ctx.snapshotId,requirement:owner,offset:String(at)})
    const response=await request('/api/v1/ai-generation-view?'+q,{headers:{'X-SAEL-Session':ctx.session||''}})
    if(!response.ok)throw Error('検証項目を取得できません。')
    const body=await response.json()
    if(body.snapshotId!==ctx.snapshotId||body.profileId!==ctx.profileId||getRequirement()!==owner||
      snapshot().snapshotId!==ctx.snapshotId||snapshot().profileId!==ctx.profileId)throw Error('表示版または要求が変更されました。')
    const data=body.data
    return {data,rows:buildRows(data.targets,data.results,{snapshotId:ctx.snapshotId,profileId:ctx.profileId,viewpointVersion:1})}
  }
  function display(at, result, state){
    offset=at
    const {data,rows}=result
    const selected=rows.some(r=>r.key===state.selected)?state.selected:
      rows.find(r=>r.key===selections.get(at))?.key||applyFilter(rows,state.filter)[0]?.key||null
    const root=document.createElement('div')
    host.replaceChildren(root)
    currentView=mountGenerationView(root,rows,{filter:state.filter,selected,
      onSource:id=>{remember();dialog.close();openAnchor(id)},
      onNextPage:()=>void advanceUnprocessed(data.nextOffset)})
    prev.disabled=at===0
    next.disabled=data.nextOffset===null
    next.onclick=()=>{remember();void load(data.nextOffset,viewState)}
    status.textContent='要求 '+owner+' · '+data.total+' 対象 · '+(at+1)+'–'+(at+rows.length)+
      ' · 生成実行は未接続'+(data.queue?' · '+data.queue.state:' · キュー未登録')+
      (data.unresolved.length?' · 未解決 '+data.unresolved.length+' 件':'')
  }
  async function load(at,state){
    const id=++ticket
    status.textContent='取得中…'
    try{
      const result=await read(at)
      if(id===ticket&&dialog.open)display(at,result,state)
    }catch(error){if(id===ticket)status.textContent=error.message}
  }
  async function advanceUnprocessed(at){
    remember()
    if(at===null){status.textContent='この条件に未処理の対象はありません。';return}
    const id=++ticket, state=viewState
    status.textContent='次の未処理を検索中…'
    try{
      while(at!==null&&id===ticket&&dialog.open){
        const result=await read(at)
        const row=applyFilter(result.rows,state.filter).find(r=>!r.processed)
        if(row){display(at,result,{...state,selected:row.key});return}
        at=result.data.nextOffset
      }
      if(id===ticket)status.textContent='この条件に未処理の対象はありません。'
    }catch(error){if(id===ticket)status.textContent=error.message}
  }
  prev.onclick=()=>{remember();void load(Math.max(0,offset-100),viewState)}
  dialog.querySelector('[data-close]').onclick=()=>dialog.close()
  dialog.onclose=()=>{remember();ticket++;currentView=null}
  button.onclick=()=>{
    const requirement=getRequirement(),ctx=snapshot()
    if(!requirement)return
    const key=JSON.stringify([ctx.snapshotId,ctx.profileId,requirement])
    owner=requirement
    if(key!==contextKey){
      contextKey=key;offset=0;viewState={filter:{},selected:null};selections.clear()
    }
    dialog.showModal();void load(offset,viewState)
  }
  return dialog
}
