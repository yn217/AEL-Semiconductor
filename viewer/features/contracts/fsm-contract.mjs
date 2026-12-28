// FSM GUI/integration (docs/41 9.4): reads the snapshot-pinned /api/fsm/{snapshot} and reuses the
// docs/73 editor view-model. Facts the API does not state are shown as 未判定, never as a value.
import {edgeViews, stateViews, selectionSync, diagnosticsView, applyLayout, semanticDigest, graphPositions, graphEdges, semanticEdit, requestDelete, tableRow} from '../operation-combination/fsm-editor.mjs'

const text = v => v == null || v === 'unknown' ? '未判定' : String(v)
const STATE_TEXT = {ok: '問題なし', issue: '要確認', unknown: '未判定'}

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

export function fsmView(entry, layout) {
  if (!entry || entry.status !== 'ok' || !entry.fsm) {
    return {id: entry && entry.id, status: 'invalid', reason: (entry && entry.reason) || '取得できません', states: [], edges: [], diagnostics: diagnosticsView({})}
  }
  const priority = new Map(entry.fsm.transitions.map(t => [t.id, t.priority]))
  const guard = new Map(entry.fsm.transitions.map(t => [t.id, t.guard]))
  const pos = (layout && layout.nodePositions) || {}
  return {
    id: entry.id, status: 'ok', digest: semanticDigest(entry.fsm),
    states: stateViews(entry.fsm).map(s => ({...s, x: pos[s.id] ? pos[s.id].x : null, y: pos[s.id] ? pos[s.id].y : null})),
    edges: edgeViews(entry.fsm).map(e => ({...e, guardText: text(guard.get(e.id)), priorityText: text(priority.get(e.id))})),
    diagnostics: diagnosticsView(entry.coreDiagnostics),
  }
}

export function moveState(layout, id, dx) {
  const current = (layout.nodePositions || {})[id] || {x: 0, y: 0}
  return applyLayout(layout, {type: 'move', id, x: current.x + dx, y: current.y})
}

// State x event table. A pair with no transition is 未判定, not a value; a transition without an event is a separate column.
export function transitionMatrix(fsm) {
  const events = [...new Set((fsm.transitions || []).map(t => t.event ?? null))]
  const byPair = new Map()
  for (const t of fsm.transitions || []) {
    const key = JSON.stringify([t.from, t.event ?? null])
    byPair.set(key, [...(byPair.get(key) || []), t.id])
  }
  return {
    events: events.map(event => ({event, label: event ?? '未判定'})),
    rows: (fsm.states || []).map(s => ({
      state: s.id, label: s.label ?? s.id,
      cells: events.map(event => {
        const ids = byPair.get(JSON.stringify([s.id, event]))
        return {event, transitions: ids || [], text: ids ? ids.join(', ') : '未判定'}
      }),
    })),
  }
}

export {selectionSync, STATE_TEXT}

function diagram(fsm, layout, selected, onSelect, onLayout) {
  const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg')
  svg.setAttribute('viewBox','0 0 900 420');svg.setAttribute('aria-label','状態遷移図')
  svg.style.cssText='width:100%;height:min(48vh,480px);border:1px solid #8795a5;touch-action:none;user-select:none'
  const make=(tag,attrs={},text)=>{const el=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))el.setAttribute(k,String(v));if(text!=null)el.textContent=text;return el}
  let positions=graphPositions(fsm,layout), vp={...layout.viewport}, drag=null
  const draw=()=>{
    svg.replaceChildren()
    const defs=make('defs'),marker=make('marker',{id:'fsm-arrow',viewBox:'0 0 10 10',refX:9,refY:5,markerWidth:7,markerHeight:7,orient:'auto-start-reverse'})
    marker.append(make('path',{d:'M 0 0 L 10 5 L 0 10 z',fill:'currentColor'}));defs.append(marker);svg.append(defs)
    const group=make('g',{transform:`translate(${vp.x} ${vp.y}) scale(${vp.zoom})`});svg.append(group)
    for(const e of graphEdges(fsm,positions,layout)){
      const g=make('g',{'data-edge':e.id,tabindex:0,role:'button','aria-label':e.label})
      const active=selected?.kind==='edge'&&selected.id===e.id
      g.append(make('path',{d:e.path,fill:'none',stroke:active?'#2583d9':'currentColor','stroke-width':active?3:1.5,'marker-end':'url(#fsm-arrow)'}))
      g.append(make('path',{d:e.path,fill:'none',stroke:'transparent','stroke-width':14}))
      g.append(make('text',{x:e.labelX,y:e.labelY,'text-anchor':'middle',fill:'currentColor','font-size':12},e.label+(e.ordinal?' #'+e.ordinal:'')))
      g.onkeydown=ev=>{if(ev.key==='Enter'||ev.key===' '){ev.preventDefault();onSelect({kind:'edge',id:e.id})}}
      group.append(g)
    }
    for(const s of stateViews(fsm)){
      const p=positions[s.id],g=make('g',{'data-state':s.id,tabindex:0,role:'button','aria-label':s.label})
      g.append(make('rect',{x:p.x-38,y:p.y-25,width:76,height:50,rx:12,fill:selected?.kind==='state'&&selected.id===s.id?'#bddcff':'var(--fsm-node-bg, #dce9f4)',stroke:'#42617b','stroke-width':s.initial?3:1.5}))
      g.append(make('text',{x:p.x,y:p.y+4,'text-anchor':'middle',fill:'#172b3d','font-size':13},s.label))
      g.onkeydown=ev=>{if(ev.key==='Enter'||ev.key===' '){ev.preventDefault();onSelect({kind:'state',id:s.id})}}
      group.append(g)
    }
  }
  const point=e=>{const p=svg.createSVGPoint();p.x=e.clientX;p.y=e.clientY;return p.matrixTransform(svg.getScreenCTM().inverse())}
  svg.onpointerdown=e=>{
    const state=e.target.closest('[data-state]')?.getAttribute('data-state'),edge=e.target.closest('[data-edge]')?.getAttribute('data-edge')
    const p=point(e);drag={state,edge,x:p.x,y:p.y,original:state?{...positions[state]}:{...vp},moved:false};svg.setPointerCapture(e.pointerId)
  }
  svg.onpointermove=e=>{
    if(!drag||drag.edge)return
    const p=point(e),dx=p.x-drag.x,dy=p.y-drag.y
    if(Math.abs(dx)+Math.abs(dy)>2)drag.moved=true
    if(!drag.moved)return
    if(drag.state)positions[drag.state]={x:drag.original.x+dx/vp.zoom,y:drag.original.y+dy/vp.zoom}
    else vp={...drag.original,x:drag.original.x+dx,y:drag.original.y+dy}
    draw()
  }
  const finish=()=>{
    if(!drag)return
    const d=drag;drag=null
    if(d.moved){onLayout({...layout,layoutRevision:(layout.layoutRevision||0)+1,nodePositions:positions,viewport:vp});return}
    if(d.state)onSelect({kind:'state',id:d.state})
    else if(d.edge)onSelect({kind:'edge',id:d.edge})
  }
  svg.onpointerup=finish;svg.onpointercancel=()=>{drag=null;positions=graphPositions(fsm,layout);vp={...layout.viewport};draw()}
  draw();return svg
}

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
    historyIndex=next;selected={...history[next].selection};render()
    dialog.scrollTop=history[next].scroll;historyButtons()
  }
  $('[data-fsm-back]').onclick=()=>step(-1)
  $('[data-fsm-forward]').onclick=()=>step(1)
  const layouts = new Map(), drafts=new Map(), modes=new Map(), draftChecks=new Map()
  const layoutKey=id=>`sael:fsm-layout:${snapshot.snapshotId}:${snapshot.profileId}:${id}`
  const saveLayout=(id,layout)=>{
    if(!current()||!result)return
    layouts.set(id,layout);try{localStorage.setItem(layoutKey(id),JSON.stringify(layout))}catch{};render()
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
        try{const saved=JSON.parse(localStorage.getItem(layoutKey(entry.id))||'null');if(saved?.fsmRef===entry.id&&saved.nodePositions&&saved.viewport&&Number.isFinite(saved.viewport.zoom)&&saved.viewport.zoom>0)layouts.set(entry.id,saved)}catch{}
      }
      const layout = layouts.get(entry.id) || {fsmRef: entry.id, layoutRevision: 0, nodePositions: {}, edgeRoutes: {}, viewport: {x: 0, y: 0, zoom: 1}}
      const view = fsmView(entry, layout)
      const section = document.createElement('section')
      section.dataset.fsmId = entry.id
      section.dataset.fsmDigest = view.digest || ''
      if (view.status !== 'ok') { section.textContent = entry.id + ': ' + view.reason; body.append(section); continue }
      const title=document.createElement('h3');title.textContent=entry.id;section.append(title)
      const toolbar=document.createElement('div'),mode=modes.get(entry.id)||'diagram'
      const buttonFor=(label,fn)=>{const b=document.createElement('button');b.textContent=label;b.onclick=fn;toolbar.append(b);return b}
      for(const [key,label] of [['diagram','遷移図'],['table','遷移表'],['matrix','状態×イベント'],['source','原文比較']])
        buttonFor(label,()=>{modes.set(entry.id,key);render()}).setAttribute('aria-pressed',String(mode===key))
      const update=op=>saveLayout(entry.id,applyLayout({...layout,nodePositions:graphPositions(entry.fsm,layout)},op))
      buttonFor('拡大',()=>update({type:'zoom',zoom:layout.viewport.zoom*1.25}))
      buttonFor('縮小',()=>update({type:'zoom',zoom:layout.viewport.zoom/1.25}))
      buttonFor('整列',()=>saveLayout(entry.id,{...layout,nodePositions:graphPositions(entry.fsm,{}),layoutRevision:(layout.layoutRevision||0)+1}))
      const draftButton=buttonFor(drafts.has(entry.id)?'draftを破棄':'draft編集',()=>{
        if(!current())return
        if(drafts.has(entry.id)){drafts.delete(entry.id);draftChecks.delete(entry.id)}else drafts.set(entry.id,structuredClone(entry.fsm));render()
      })
      if(drafts.has(entry.id))buttonFor('draftを再検査',async()=>{
        if(!current())return
        const draft=drafts.get(entry.id),digest=semanticDigest(draft)
        try{
          const response=await request('/api/v1/fsm-draft-preview',{method:'POST',
            headers:{'Content-Type':'application/json','X-SAEL-Session':snapshot.session||''},
            body:JSON.stringify({snapshotId:snapshot.snapshotId,profileId:snapshot.profileId,fsm:draft})})
          if(!response.ok)throw Error('draftを検査できません。')
          const checked=await response.json()
          if(!current()||checked.snapshotId!==currentSnapshot()||checked.profileId!==currentProfile()||
              !drafts.has(entry.id)||semanticDigest(drafts.get(entry.id))!==digest)return
          draftChecks.set(entry.id,{digest,diagnostics:checked.coreDiagnostics});render()
        }catch(error){$('[data-fsm-status]').textContent=error.message}
      })
      section.append(toolbar)
      const localSelection=selectionFor(selected,entry.id)
      const selectItem=selection=>{
        if(!current())return
        selected={...selection,fsmId:entry.id};visit(selected);render()
        dialog.dispatchEvent(new CustomEvent('sael:fsm-select',{detail:{
          ...selectionSync(entry.fsm,selection).event?.detail, fsmId:entry.id,
          snapshotId:result.snapshotId, profileId:result.profileId}}))
      }
      if(mode==='diagram')section.append(diagram(entry.fsm,layout,localSelection,selectItem,l=>saveLayout(entry.id,l)))
      const states = document.createElement('table')
      for (const s of view.states) {
        const tr = document.createElement('tr')
        tr.dataset.fsmState = s.id
        tr.onclick=()=>selectItem({kind:'state',id:s.id})
        cell(tr, s.id); cell(tr, s.label); cell(tr, s.initial===true?'初期':s.initial===false?'非初期':'初期状態 未判定'); cell(tr, s.x == null ? '' : 'x=' + s.x)
        const move = document.createElement('button')
        move.dataset.fsmMove = s.id; move.textContent = '→'
        move.onclick = event => {event.stopPropagation();saveLayout(entry.id,moveState({...layout,nodePositions:graphPositions(entry.fsm,layout)},s.id,40))}
        const td = document.createElement('td'); td.append(move); tr.append(td)
        states.append(tr)
      }
      const edges = document.createElement('table')
      for (const e of view.edges) {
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
        const matrix=transitionMatrix(entry.fsm),table=document.createElement('table'),head=document.createElement('tr')
        cell(head,'状態 / イベント');for(const e of matrix.events)cell(head,e.label);table.append(head)
        for(const row of matrix.rows){
          const tr=document.createElement('tr');tr.dataset.fsmState=row.state;cell(tr,row.label)
          for(const c of row.cells){
            const td=cell(tr,c.text)
            if(c.transitions.length===1){
              const pick=document.createElement('button');pick.textContent=c.text;pick.dataset.fsmCell=c.transitions[0]
              pick.onclick=()=>selectItem({kind:'edge',id:c.transitions[0]});td.textContent='';td.append(pick)
            }
          }
          table.append(tr)
        }
        section.append(table)
      }
      else if(mode!=='source')section.append(states,edges)
      else {
        const picker=document.createElement('select'),placeholder=document.createElement('option')
        placeholder.textContent='状態・遷移を選択';placeholder.value='';picker.append(placeholder)
        const choices=[...entry.fsm.states.map(s=>({kind:'state',id:s.id})),...entry.fsm.transitions.map(t=>({kind:'edge',id:t.id}))]
        choices.forEach((s,i)=>{const option=document.createElement('option');option.value=String(i);option.textContent=s.kind+' '+s.id;picker.append(option)})
        if(localSelection){const i=choices.findIndex(s=>s.kind===localSelection.kind&&s.id===localSelection.id);if(i>=0)picker.value=String(i)}
        picker.onchange=()=>{if(picker.value!=='')selectItem(choices[Number(picker.value)])};section.append(picker)
      }
      const selection=localSelection
      const detail=selection?tableRow(entry.fsm,selection):null
      if(detail){
        const panel=document.createElement('section'),pre=document.createElement('pre');pre.textContent=JSON.stringify(detail,null,2);panel.append(pre)
        if(mode==='source'){
          const excerpt=document.createElement('pre');excerpt.textContent='原文位置を選択してください。'
          for(const anchor of detail.anchors){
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
        for(const anchor of detail.anchors){const link=document.createElement('button');link.textContent='原文 '+anchor
          link.onclick=()=>{dialog.close();window.dispatchEvent(new CustomEvent('sael:anchor-jump',{detail:{id:anchor}}))};panel.append(link)}
        if(drafts.has(entry.id)){
          if(detail.kind==='edge'){
            const input=document.createElement('textarea');input.value=detail.guard??'';panel.append(input)
            const save=document.createElement('button');save.textContent='guardをdraftに反映';save.onclick=()=>{
              if(!current())return
              const edited=semanticEdit('draft',entry.fsm,{id:detail.id,patch:{guard:input.value}})
              if(edited.ok){drafts.set(entry.id,edited.fsm);render()}}
            panel.append(save)
          }
          const del=document.createElement('button');del.textContent='削除影響を確認';del.onclick=()=>{
            if(!current())return
            const impact=requestDelete('draft',entry.fsm,selection)
            if(!impact.ok||!window.confirm('影響: '+JSON.stringify(impact.impact)))return
            const f=structuredClone(entry.fsm)
            if(selection.kind==='edge')f.transitions=f.transitions.filter(t=>t.id!==selection.id)
            else{f.states=f.states.filter(s=>s.id!==selection.id);f.transitions=f.transitions.filter(t=>t.from!==selection.id&&t.to!==selection.id)}
            drafts.set(entry.id,f);selected=null;render()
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
  dialog.onclose=()=>{active?.abort();previewRequest?.abort()}
  $('[data-close]').onclick = () => dialog.close()
  $('[data-fsm-reload]').onclick = load
  button.onclick = () => { dialog.showModal(); load() }
  window.addEventListener('sael:fsm-reveal', async event => {
    const request = event.detail
    if (!current()||!request || request.snapshotId !== currentSnapshot() || request.profileId !== currentProfile()) return
    if (!result || result.snapshotId !== currentSnapshot()) await load()
    const match = resolveFsmReveal(result, request)
    if (!match || request.snapshotId !== currentSnapshot()) return
    selected = match;visit(match)
    if (!dialog.open) dialog.showModal()
    render()
  })
}
