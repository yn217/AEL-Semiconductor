// FSM GUI/integration (docs/41 9.4): reads the snapshot-pinned /api/fsm/{snapshot} and reuses the
// docs/73 editor view-model. Facts the API does not state are shown as 未判定, never as a value.
import {edgeViews, stateViews, selectionSync, diagnosticsView, applyLayout, semanticDigest, graphPositions, fitGraphViewport, semanticEdit, requestDelete, tableRow} from '../operation-combination/fsm-editor.mjs'
import {diagram} from './fsm-diagram.mjs'

const text = v => v == null || v === 'unknown' ? '未判定' : String(v)
const STATE_TEXT = {ok: '問題なし', issue: '要確認', unknown: '未判定'}
const viewCache=new WeakMap()

export function selectionFor(selected, fsmId) {
  return selected?.fsmId === fsmId ? selected : null
}

// Resolve a return from an explicitly linked source/RTL/checker to one FSM item.
// Ambiguous or stale anchors must never select an arbitrary transition.
export function resolveFsmReveal(result, request) {
  if (!result || !request || !request.snapshotId || !request.profileId ||
      result.snapshotId !== request.snapshotId || result.profileId !== request.profileId) return null
  const matches = []
  for (const entry of result.fsms || []) {
    if (entry.status !== 'ok' || !entry.fsm || (request.fsmId && entry.id !== request.fsmId)) continue
    for (const [kind, items] of [['state', entry.fsm.states], ['edge', entry.fsm.transitions]]) {
      for (const item of items || []) {
        const byId = request.kind === kind && request.id === item.id
        const byAnchor = typeof request.anchorId === 'string' && (item.anchors || []).includes(request.anchorId)
        if (byId || byAnchor) matches.push({ fsmId: entry.id, kind, id: item.id })
      }
    }
  }
  return matches.length === 1 ? matches[0] : null
}

export function acceptResponse(result, snapshot, profile) {
  if (!result || typeof result !== 'object') return {ok: false, reason: 'invalid'}
  if (result.snapshotId !== snapshot) return {ok: false, reason: 'snapshot-mismatch'}
  if (profile != null && result.profileId !== profile) return {ok: false, reason: 'profile-mismatch'}
  return {ok: true}
}

// A failed reload keeps the last result only while it still belongs to the requested snapshot.
export function resultAfterFailure(previous, snapshotId, profileId) {
  return previous && previous.snapshotId === snapshotId &&
    (profileId===undefined||previous.profileId===profileId) ? previous : null
}

export function validStoredLayout(layout,id){
  const coordinate=n=>Number.isFinite(n)&&Math.abs(n)<=1e9
  const point=p=>p&&coordinate(p.x)&&coordinate(p.y)
  return !!(layout&&layout.fsmRef===id&&Number.isSafeInteger(layout.layoutRevision)&&layout.layoutRevision>=0&&
    layout.nodePositions&&typeof layout.nodePositions==='object'&&!Array.isArray(layout.nodePositions)&&
    Object.values(layout.nodePositions).every(point)&&layout.edgeRoutes&&typeof layout.edgeRoutes==='object'&&
    Object.values(layout.edgeRoutes).every(route=>Array.isArray(route)&&route.every(p=>Array.isArray(p)
      ?p.length===2&&p.every(coordinate):point(p)))&&point(layout.viewport)&&
    Number.isFinite(layout.viewport.zoom)&&layout.viewport.zoom>=0.01&&layout.viewport.zoom<=10)
}

export function fsmView(entry, layout) {
  if (!entry || entry.status !== 'ok' || !entry.fsm) {
    return {id: entry && entry.id, status: 'invalid', reason: (entry && entry.reason) || '取得できません', states: [], edges: [], diagnostics: diagnosticsView({})}
  }
  let layouts=viewCache.get(entry.fsm)
  if(!layouts){layouts=new WeakMap();viewCache.set(entry.fsm,layouts)}
  if(layout&&layouts.has(layout))return {...layouts.get(layout),diagnostics:diagnosticsView(entry.coreDiagnostics)}
  const priority = new Map(entry.fsm.transitions.map(t => [t.id, t.priority]))
  const guard = new Map(entry.fsm.transitions.map(t => [t.id, t.guard]))
  const pos = (layout && layout.nodePositions) || {}
  const view={
    id: entry.id, status: 'ok', digest: semanticDigest(entry.fsm),
    states: stateViews(entry.fsm).map(s => ({...s, x: pos[s.id] ? pos[s.id].x : null, y: pos[s.id] ? pos[s.id].y : null})),
    edges: edgeViews(entry.fsm).map(e => ({...e, guardText: text(guard.get(e.id)), priorityText: text(priority.get(e.id))})),
    diagnostics: diagnosticsView(entry.coreDiagnostics),
  }
  if(layout)layouts.set(layout,view)
  return view
}

export function moveState(layout, id, dx) {
  const current = (layout.nodePositions || {})[id] || {x: 0, y: 0}
  return applyLayout(layout, {type: 'move', id, x: current.x + dx, y: current.y})
}

// State x event table. A pair with no transition is 未判定, not a value; a transition without an event is a separate column.
export function transitionMatrix(fsm,{rowStart=0,rowSize=Infinity,eventStart=0,eventSize=Infinity}={}) {
  const events = [...new Set((fsm.transitions || []).map(t => t.event ?? null))]
  const byPair = new Map()
  for (const t of fsm.transitions || []) {
    const key = JSON.stringify([t.from, t.event ?? null])
    if(!byPair.has(key))byPair.set(key,[])
    byPair.get(key).push(t.id)
  }
  const visibleEvents=events.slice(eventStart,eventStart+eventSize)
  return {
    events: visibleEvents.map(event => ({event, label: event ?? '未判定'})),
    totalRows:(fsm.states||[]).length,totalEvents:events.length,
    rows: (fsm.states || []).slice(rowStart,rowStart+rowSize).map(s => ({
      state: s.id, label: s.label ?? s.id,
      cells: visibleEvents.map(event => {
        const ids = byPair.get(JSON.stringify([s.id, event]))
        return {event, transitions: ids || [], text: ids ? ids.join(', ') : '未判定'}
      }),
    })),
  }
}

export {selectionSync, STATE_TEXT}

export function setupFsmContract(button, {request, snapshot, currentSnapshot = () => snapshot.snapshotId,
  currentProfile = () => snapshot.profileId}) {
  const dialog = document.createElement('dialog')
  dialog.id = 'fsm-view'
  dialog.className = 'decision-preview'
  dialog.setAttribute('aria-label', 'FSM')
  dialog.innerHTML = '<header><strong>FSM</strong><button data-fsm-back disabled>戻る</button><button data-fsm-forward disabled>進む</button><button data-fsm-reload>再読込</button><button data-close>閉じる</button></header>' +
    '<p role="status" data-fsm-status></p><div data-fsm-body></div>'
  document.body.append(dialog)
  const $ = s => dialog.querySelector(s)
  let result = null, active = null, selected = null
  let previewRequest=null
  let history=[],historyIndex=-1
  const locateSelection=selection=>{
    if(!selection)return
    const original=result?.fsms?.find(f=>f.id===selection.fsmId),fsm=drafts?.get(selection.fsmId)||original?.fsm
    if(!fsm)return
    const items=selection.kind==='state'?fsm.states:fsm.transitions,index=items.findIndex(i=>i.id===selection.id)
    if(index>=0)pages.set(selection.fsmId+'/'+selection.kind,Math.floor(index/100))
    if(selection.kind==='edge'&&index>=0){
      const edge=items[index],row=fsm.states.findIndex(s=>s.id===edge.from),events=[...new Set(fsm.transitions.map(t=>t.event??null))]
      if(row>=0)pages.set(selection.fsmId+'/matrix-row',Math.floor(row/30))
      pages.set(selection.fsmId+'/matrix-event',Math.floor(events.indexOf(edge.event??null)/12))
    }
  }
  const current=()=>currentSnapshot()===snapshot.snapshotId&&currentProfile()===snapshot.profileId
  const historyButtons=()=>{
    $('[data-fsm-back]').disabled=historyIndex<=0
    $('[data-fsm-forward]').disabled=historyIndex>=history.length-1
  }
  function visit(selection){
    if(historyIndex>=0)history[historyIndex].scroll=dialog.scrollTop
    if(historyIndex>=0&&JSON.stringify(history[historyIndex].selection)===JSON.stringify(selection))return
    history=history.slice(0,historyIndex+1)
    history.push({selection:{...selection},scroll:dialog.scrollTop})
    historyIndex=history.length-1;historyButtons()
  }
  function step(delta){
    const next=historyIndex+delta
    if(!current()||next<0||next>=history.length)return
    if(historyIndex>=0)history[historyIndex].scroll=dialog.scrollTop
    historyIndex=next;selected={...history[next].selection};locateSelection(selected);render()
    dialog.scrollTop=history[next].scroll;historyButtons()
  }
  $('[data-fsm-back]').onclick=()=>step(-1)
  $('[data-fsm-forward]').onclick=()=>step(1)
  const layouts = new Map(), drafts=new Map(), modes=new Map(), draftChecks=new Map(),pages=new Map(),draftHistory=new Map(),checks=new Map()
  const layoutKey=id=>`sael:fsm-layout:${snapshot.projectId||'local'}:${snapshot.snapshotId}:${snapshot.profileId}:${id}`
  const saveLayout=(id,layout)=>{
    if(!current()||!result)return
    if(!validStoredLayout(layout,id)){$('[data-fsm-status]').textContent='配置が不正です。';return}
    try{
      const saved=JSON.parse(localStorage.getItem(layoutKey(id))||'null')
      if(validStoredLayout(saved,id)&&saved.layoutRevision!==layout.layoutRevision-1){
        layouts.set(id,saved);$('[data-fsm-status]').textContent='配置の版が変わりました。最新の配置を表示しました。';render();return
      }
      localStorage.setItem(layoutKey(id),JSON.stringify(layout))
    }catch{$('[data-fsm-status]').textContent='配置を保存できません。画面内の変更を保持します。'}
    layouts.set(id,layout);render()
  }
  const setDraft=(id,next)=>{
    const old=drafts.get(id),h=draftHistory.get(id)||{undo:[],redo:[]}
    if(old){h.undo.push(old);if(h.undo.length>50)h.undo.shift();h.redo=[]}
    draftHistory.set(id,h);drafts.set(id,next);draftChecks.delete(id);checks.get(id)?.abort()
  }
  const cell = (tr, value, attrs = {}) => { const td = document.createElement('td'); td.textContent = value; Object.assign(td.dataset, attrs); tr.append(td); return td }
  const render = () => {
    const body = $('[data-fsm-body]')
    body.replaceChildren()
    dialog.dataset.fsmVersion = result ? result.snapshotId : ''
    if (!current()||!result || result.status !== 'ok') return
    for (const original of result.fsms) {
      const entry={...original,fsm:drafts.get(original.id)||original.fsm}
      if(!layouts.has(entry.id)){
        try{const saved=JSON.parse(localStorage.getItem(layoutKey(entry.id))||'null');if(validStoredLayout(saved,entry.id))layouts.set(entry.id,saved)}catch{}
      }
      if(!layouts.has(entry.id)){
        const initialPositions=graphPositions(entry.fsm,{})
        layouts.set(entry.id,{fsmRef:entry.id,layoutRevision:0,nodePositions:{},edgeRoutes:{},
          viewport:entry.fsm.states.length<=200?fitGraphViewport(initialPositions):{x:0,y:0,zoom:1}})
      }
      const layout=layouts.get(entry.id)
      const view = fsmView(entry, layout)
      const section = document.createElement('section')
      section.dataset.fsmId = entry.id
      section.dataset.fsmDigest = view.digest || ''
      if (view.status !== 'ok') { section.textContent = entry.id + ': ' + view.reason; body.append(section); continue }
      const title=document.createElement('h3');title.textContent=entry.id;section.append(title)
      const toolbar=document.createElement('div'),mode=modes.get(entry.id)||'diagram'
      const buttonFor=(label,fn)=>{const b=document.createElement('button');b.textContent=label;b.onclick=fn;toolbar.append(b);return b}
      for(const [key,label] of [['diagram','遷移図'],['table','遷移表'],['matrix','状態×イベント'],['source','原文比較']])
        buttonFor(label,()=>{
          modes.set(entry.id,key);locateSelection(localSelection)
          const centered=key==='diagram'?focusLayout(localSelection):null
          if(centered)saveLayout(entry.id,centered);else render()
        }).setAttribute('aria-pressed',String(mode===key))
      const update=op=>saveLayout(entry.id,applyLayout({...layout,nodePositions:graphPositions(entry.fsm,layout)},op))
      const zoomBy=factor=>{
        const v=layout.viewport,zoom=Math.min(10,Math.max(0.01,v.zoom*factor))
        const viewport={x:450-(450-v.x)*zoom/v.zoom,y:210-(210-v.y)*zoom/v.zoom,zoom}
        saveLayout(entry.id,{...layout,viewport,layoutRevision:layout.layoutRevision+1})
      }
      buttonFor('拡大',()=>zoomBy(1.25))
      buttonFor('縮小',()=>zoomBy(0.8))
      buttonFor('全体表示',()=>saveLayout(entry.id,{...layout,viewport:fitGraphViewport(graphPositions(entry.fsm,layout)),layoutRevision:layout.layoutRevision+1}))
      buttonFor('整列',()=>saveLayout(entry.id,{...layout,nodePositions:graphPositions(entry.fsm,{}),layoutRevision:(layout.layoutRevision||0)+1}))
      const draftButton=buttonFor(drafts.has(entry.id)?'draftを破棄':'draft編集',()=>{
        if(!current())return
        if(drafts.has(entry.id)){drafts.delete(entry.id);draftChecks.delete(entry.id);draftHistory.delete(entry.id);checks.get(entry.id)?.abort()}
        else drafts.set(entry.id,structuredClone(entry.fsm));render()
      })
      if(drafts.has(entry.id))for(const [label,direction] of [['draftを戻す','undo'],['draftを進める','redo']]){
        const h=draftHistory.get(entry.id)
        const b=buttonFor(label,()=>{
          const history=draftHistory.get(entry.id),source=history?.[direction]
          if(!current()||!source?.length)return
          history[direction==='undo'?'redo':'undo'].push(drafts.get(entry.id))
          drafts.set(entry.id,source.pop());draftChecks.delete(entry.id);checks.get(entry.id)?.abort();render()
        });b.disabled=!h?.[direction]?.length
      }
      if(drafts.has(entry.id))buttonFor('draftを再検査',async()=>{
        if(!current())return
        const draft=drafts.get(entry.id),digest=semanticDigest(draft)
        checks.get(entry.id)?.abort()
        const controller=new AbortController();checks.set(entry.id,controller)
        try{
          const response=await request('/api/v1/fsm-draft-preview',{method:'POST',signal:controller.signal,
            headers:{'Content-Type':'application/json','X-SAEL-Session':snapshot.session||''},
            body:JSON.stringify({snapshotId:snapshot.snapshotId,profileId:snapshot.profileId,fsm:draft})})
          if(!response.ok)throw Error('draftを検査できません。')
          const checked=await response.json()
          if(controller.signal.aborted||!current()||checked.snapshotId!==currentSnapshot()||checked.profileId!==currentProfile()||
              !drafts.has(entry.id)||semanticDigest(drafts.get(entry.id))!==digest)return
          draftChecks.set(entry.id,{digest,diagnostics:checked.coreDiagnostics});render()
        }catch(error){if(!controller.signal.aborted&&current())$('[data-fsm-status]').textContent=error.message}
      })
      section.append(toolbar)
      const localSelection=selectionFor(selected,entry.id)
      const pageKey=kind=>entry.id+'/'+kind
      const focusLayout=selection=>{
        if(!selection)return null
        const positions=graphPositions(entry.fsm,layout)
        const edge=selection.kind==='edge'?entry.fsm.transitions.find(t=>t.id===selection.id):null
        const a=positions[edge?edge.from:selection.id],b=edge?positions[edge.to]:a
        if(!a||!b)return null
        const x=(a.x+b.x)/2,y=(a.y+b.y)/2,v=layout.viewport
        if(x*v.zoom+v.x>=40&&x*v.zoom+v.x<=860&&y*v.zoom+v.y>=40&&y*v.zoom+v.y<=380)return null
        return {...layout,viewport:{x:450-x*v.zoom,y:210-y*v.zoom,zoom:v.zoom},layoutRevision:layout.layoutRevision+1}
      }
      const getPage=kind=>pages.get(pageKey(kind))||0
      const setPage=(kind,n)=>{pages.set(pageKey(kind),n);render()}
      const pager=(kind,total,size,label)=>{
        const nav=document.createElement('nav'),page=getPage(kind),prev=document.createElement('button'),next=document.createElement('button')
        prev.textContent=label+' 前へ';next.textContent=label+' 次へ';prev.disabled=page===0;next.disabled=(page+1)*size>=total
        prev.onclick=()=>setPage(kind,Math.max(0,page-1));next.onclick=()=>setPage(kind,page+1)
        const count=document.createElement('span');count.textContent=` ${page+1} / ${Math.max(1,Math.ceil(total/size))} `
        nav.append(prev,count,next);return nav
      }
      const selectItem=selection=>{
        if(!current())return
        const items=selection.kind==='state'?entry.fsm.states:entry.fsm.transitions
        const i=items.findIndex(item=>item.id===selection.id)
        if(i>=0)pages.set(pageKey(selection.kind),Math.floor(i/100))
        selected={...selection,fsmId:entry.id};locateSelection(selected);visit(selected)
        const centered=mode==='diagram'?focusLayout(selection):null
        if(centered)saveLayout(entry.id,centered);else render()
        dialog.dispatchEvent(new CustomEvent('sael:fsm-select',{detail:{
          ...selectionSync(entry.fsm,selection).event?.detail, fsmId:entry.id,
          snapshotId:result.snapshotId, profileId:result.profileId}}))
      }
      if(mode==='diagram')section.append(diagram(entry.fsm,layout,localSelection,selectItem,l=>saveLayout(entry.id,l)))
      const states = document.createElement('table')
      const statePage=Math.min(getPage('state'),Math.max(0,Math.ceil(view.states.length/100)-1))
      pages.set(pageKey('state'),statePage)
      for (const s of view.states.slice(statePage*100,(statePage+1)*100)) {
        const tr = document.createElement('tr')
        tr.dataset.fsmState = s.id
        tr.setAttribute('aria-selected',String(localSelection?.kind==='state'&&localSelection.id===s.id))
        tr.onclick=()=>selectItem({kind:'state',id:s.id})
        cell(tr, s.id); cell(tr, s.label); cell(tr, s.initial===true?'初期':s.initial===false?'非初期':'初期状態 未判定'); cell(tr, s.x == null ? '' : 'x=' + s.x)
        const move = document.createElement('button')
        move.dataset.fsmMove = s.id; move.textContent = '→'
        move.onclick = event => {event.stopPropagation();saveLayout(entry.id,moveState({...layout,nodePositions:graphPositions(entry.fsm,layout)},s.id,40))}
        const td = document.createElement('td'); td.append(move); tr.append(td)
        states.append(tr)
      }
      const edges = document.createElement('table')
      const edgePage=Math.min(getPage('edge'),Math.max(0,Math.ceil(view.edges.length/100)-1))
      pages.set(pageKey('edge'),edgePage)
      for (const e of view.edges.slice(edgePage*100,(edgePage+1)*100)) {
        const tr = document.createElement('tr')
        tr.dataset.fsmEdge = e.id
        tr.setAttribute('aria-selected', String(localSelection?.kind==='edge'&&localSelection.id===e.id))
        cell(tr, e.id); cell(tr, e.from + '→' + e.to); cell(tr, e.guardText); cell(tr, '優先順位: ' + e.priorityText)
        tr.onclick = () => selectItem({kind:'edge',id:e.id})
        edges.append(tr)
      }
      const diag = document.createElement('ul')
      for (const d of view.diagnostics) {
        const li = document.createElement('li')
        li.dataset.fsmDiagnostic = d.kind; li.dataset.state = d.state
        li.textContent = d.kind + ': ' + STATE_TEXT[d.state] + (d.refs.length ? ' (' + d.refs.join(', ') + ')' : '')
        diag.append(li)
      }
      if(mode==='matrix'){
        const matrix=transitionMatrix(entry.fsm,{rowStart:getPage('matrix-row')*30,rowSize:30,
          eventStart:getPage('matrix-event')*12,eventSize:12}),table=document.createElement('table'),head=document.createElement('tr')
        cell(head,'状態 / イベント');for(const e of matrix.events)cell(head,e.label);table.append(head)
        for(const row of matrix.rows){
          const tr=document.createElement('tr');tr.dataset.fsmState=row.state;cell(tr,row.label)
          for(const c of row.cells){
            const td=cell(tr,c.text)
            if(c.transitions.length){
              td.textContent=''
              for(const id of c.transitions){const pick=document.createElement('button');pick.textContent=id;pick.dataset.fsmCell=id
                pick.onclick=()=>selectItem({kind:'edge',id});td.append(pick)}
            }
          }
          table.append(tr)
        }
        section.append(pager('matrix-row',matrix.totalRows,30,'状態'),pager('matrix-event',matrix.totalEvents,12,'イベント'),table)
      }
      else if(mode!=='source'){
        if(view.states.length>100)section.append(pager('state',view.states.length,100,'状態'))
        section.append(states)
        if(view.edges.length>100)section.append(pager('edge',view.edges.length,100,'遷移'))
        section.append(edges)
      }
      else {
        const picker=document.createElement('select'),filter=document.createElement('input')
        filter.type='search';filter.placeholder='状態・遷移IDで検索';filter.setAttribute('aria-label','状態・遷移IDで検索')
        const choices=[...entry.fsm.states.map(s=>({kind:'state',id:s.id})),...entry.fsm.transitions.map(t=>({kind:'edge',id:t.id}))]
        const fill=()=>{
          picker.replaceChildren();const placeholder=document.createElement('option');placeholder.textContent='状態・遷移を選択';placeholder.value='';picker.append(placeholder)
          const query=filter.value.toLowerCase(),selectedIndex=choices.findIndex(s=>s.kind===localSelection?.kind&&s.id===localSelection.id)
          const matches=[]
          for(let i=0;i<choices.length&&matches.length<100;i++)if(choices[i].id.toLowerCase().includes(query))matches.push(i)
          if(!query&&selectedIndex>=0&&!matches.includes(selectedIndex))matches.push(selectedIndex)
          for(const i of matches){const s=choices[i],option=document.createElement('option');option.value=String(i);option.textContent=s.kind+' '+s.id;picker.append(option)}
          if(!query&&selectedIndex>=0)picker.value=String(selectedIndex)
        }
        fill();filter.oninput=fill
        picker.onchange=()=>{if(picker.value!=='')selectItem(choices[Number(picker.value)])};section.append(filter,picker)
      }
      const selection=localSelection
      const detail=selection?tableRow(entry.fsm,selection):null
      if(detail){
        const panel=document.createElement('section'),pre=document.createElement('pre');pre.textContent=JSON.stringify(detail,null,2);panel.append(pre)
        const detailAnchors=[...new Set([...(detail.anchors||[]),...(detail.guardAnchors||[])])]
        if(mode==='source'){
          const excerpt=document.createElement('pre');excerpt.textContent='原文位置を選択してください。'
          for(const anchor of detailAnchors){
            const compare=document.createElement('button');compare.textContent=anchor+' を比較'
            compare.onclick=async()=>{
              previewRequest?.abort()
              const controller=previewRequest=new AbortController()
              excerpt.textContent='原文取得中…'
              try{
                const response=await request('/api/browse/'+snapshot.snapshotId+'/anchor/'+encodeURIComponent(anchor),
                  {signal:controller.signal,headers:{'X-SAEL-Session':snapshot.session||''}})
                if(!response.ok)throw Error('原文アンカーを取得できません。')
                const record=await response.json(),span=record.snapshot?.span,hash=record.snapshot?.contentHash
                if(record.kind!=='Anchor'||!record.artifact||!span||!hash)throw Error('原文位置は未解決です。')
                const end=Math.min(span.endLine,span.startLine+7)
                const path=[record.artifact,hash,span.startLine,span.startColumn,end,
                  end===span.endLine?span.endColumn:1].join('/')
                const raw=await request('/api/range/'+path,{signal:controller.signal})
                if(!raw.ok)throw Error('原文を取得できません。')
                const data=await raw.json()
                if(!controller.signal.aborted&&current()&&excerpt.isConnected)excerpt.textContent=data.text??'未判定'
              }catch(error){if(!controller.signal.aborted&&current()&&excerpt.isConnected)excerpt.textContent=error.message}
            }
            panel.append(compare)
          }
          panel.append(excerpt)
        }
        for(const [targetKind,label] of [['rtl','RTLと比較'],['verification','検証パタンと比較']]){
          const open=document.createElement('button');open.textContent=label
          open.onclick=()=>{dialog.close();window.dispatchEvent(new CustomEvent('sael:fsm-select',{
            detail:{...selectionSync(entry.fsm,selection).event?.detail, targetKind, fsmId:entry.id,
              snapshotId:result.snapshotId, profileId:result.profileId}}))};panel.append(open)
        }
        for(const anchor of detailAnchors){const link=document.createElement('button');link.textContent='原文 '+anchor
          link.onclick=()=>{dialog.close();window.dispatchEvent(new CustomEvent('sael:anchor-jump',{detail:{id:anchor}}))};panel.append(link)}
        if(drafts.has(entry.id)){
          if(detail.kind==='edge'){
            const input=document.createElement('textarea');input.value=detail.guard??'';panel.append(input)
            input.setAttribute('aria-label','guard')
            const fields={}
            for(const key of ['event','priority','action','timing']){
              const label=document.createElement('label'),field=document.createElement('input')
              label.textContent=key+' ';field.value=detail[key]??'';field.dataset.fsmField=key
              if(key==='priority'){field.type='number';field.step='1'}
              label.append(field);panel.append(label);fields[key]=field
            }
            const save=document.createElement('button');save.textContent='guardをdraftに反映';save.onclick=()=>{
              if(!current())return
              const priority=fields.priority.value===''?null:Number(fields.priority.value)
              const patch={guard:input.value,event:fields.event.value||null,priority,
                action:fields.action.value||null,timing:fields.timing.value||null}
              const edited=semanticEdit('draft',entry.fsm,{id:detail.id,patch})
              if(edited.ok){setDraft(entry.id,edited.fsm);render()}
              else $('[data-fsm-status]').textContent=edited.reason}
            panel.append(save)
          }
          const del=document.createElement('button');del.textContent='削除影響を確認';del.onclick=()=>{
            if(!current())return
            const impact=requestDelete('draft',entry.fsm,selection)
            if(!impact.ok||!window.confirm('影響: '+JSON.stringify(impact.impact)))return
            const f=structuredClone(entry.fsm)
            if(selection.kind==='edge')f.transitions=f.transitions.filter(t=>t.id!==selection.id)
            else{f.states=f.states.filter(s=>s.id!==selection.id);f.transitions=f.transitions.filter(t=>t.from!==selection.id&&t.to!==selection.id)}
            setDraft(entry.id,f);selected=null;render()
          };panel.append(del)
        }
        section.append(panel)
      }else if(mode==='source')section.append(document.createTextNode('状態または遷移を選択してください。'))
      if(!drafts.has(entry.id))section.append(diag)
      else{
        const check=draftChecks.get(entry.id)
        if(check?.digest===semanticDigest(entry.fsm)){
          for(const d of diagnosticsView(check.diagnostics)){
            const note=document.createElement('p');note.textContent=d.kind+' · '+STATE_TEXT[d.state]+' '+d.refs.join(', ');section.append(note)
          }
        }else{const note=document.createElement('p');note.textContent='draft · 診断は再検査まで未判定';section.append(note)}
      }
      body.append(section)
    }
    if (result.excluded) { const p = document.createElement('p'); p.dataset.fsmExcluded = result.excluded; p.textContent = '別profile/版の記録 ' + result.excluded + ' 件を除外'; body.append(p) }
  }
  const load = async () => {
    active?.abort()
    if(!current()){$('[data-fsm-status]').textContent='版または profile が変わりました。画面を再読込してください。';render();return}
    const controller = active = new AbortController()
    const asked = currentSnapshot()
    $('[data-fsm-status]').textContent = '取得中…'
    dialog.dataset.fsmStale = 'true'
    try {
      const response = await request('/api/fsm/' + asked, {signal: controller.signal})
      if (!response.ok) throw new Error(response.status === 409 ? 'スナップショットを再読込してください' : '取得できません')
      const data = await response.json()
      if (controller.signal.aborted || !current() || asked !== currentSnapshot()) return
      const verdict = acceptResponse(data, asked, snapshot.profileId)
      if (!verdict.ok) throw new Error('版が一致しない応答を破棄しました (' + verdict.reason + ')')
      result = data
      dialog.dataset.fsmStale = 'false'
      $('[data-fsm-status]').textContent = data.status === 'ok' ? '取得済み (profile ' + data.profileId + ')' : '未判定: ' + (data.reason || '')
      render()
    } catch (error) {
      if (error.name !== 'AbortError') { result = current()?resultAfterFailure(result, asked, snapshot.profileId):null; $('[data-fsm-status]').textContent = error.message; render() }
    }
  }
  dialog.onclose=()=>{active?.abort();previewRequest?.abort();for(const c of checks.values())c.abort()}
  window.addEventListener('storage',event=>{
    if(!current()||!result||!event.newValue)return
    for(const id of layouts.keys())if(event.key===layoutKey(id)){
      try{
        const incoming=JSON.parse(event.newValue),previous=layouts.get(id)
        if(validStoredLayout(incoming,id)&&incoming.layoutRevision>previous.layoutRevision){
          layouts.set(id,incoming);$('[data-fsm-status]').textContent='別画面の新しい配置を読み込みました。';render()
        }
      }catch{}
    }
  })
  $('[data-close]').onclick = () => dialog.close()
  $('[data-fsm-reload]').onclick = load
  button.onclick = () => { dialog.showModal(); load() }
  window.addEventListener('sael:fsm-reveal', async event => {
    const request = event.detail
    if (!current()||!request || request.snapshotId !== currentSnapshot() || request.profileId !== currentProfile()) return
    if (!result || result.snapshotId !== currentSnapshot()) await load()
    const match = resolveFsmReveal(result, request)
    if (!match || request.snapshotId !== currentSnapshot()) return
    selected = match;locateSelection(match);visit(match)
    if (!dialog.open) dialog.showModal()
    render()
  })
}
