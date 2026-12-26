// SpecEditorShell (docs/67 §6.1): a Viewer inside the shared CompareWorkspace.
// Pure state functions plus a small DOM renderer. No persistent Inspector.
export const tabs = Object.freeze([
  {id:'source',label:'原文'},
  {id:'markdown',label:'Markdown'},
  {id:'structure',label:'要求構造'}
])
export const toolbarActions = Object.freeze([
  {id:'add',label:'追加'},{id:'delete',label:'削除'},{id:'undo',label:'undo'},
  {id:'redo',label:'redo'},{id:'validate',label:'検査'},{id:'diff',label:'差分確認'}
])
export const draftStates = Object.freeze(['read_only','editing','dirty','validating','review_ready','submitted','conflict','discarded'])
const rightKinds = new Set(['rtl','pattern','diff','merge'])
const editingStates = new Set(['editing','dirty','validating','review_ready'])
const selectionSources = {chapter:'navigator',table_cell:'gutter'}

const validSpan = span => !!span && Number.isInteger(span.start) && Number.isInteger(span.end) &&
  span.start >= 0 && span.end > span.start

// An element is editable only when its display position maps back to a canonical byte span.
export function elementEditability(element, shell){
  if(shell?.readOnly !== false) return {editable:false, reason:'read_only'}
  if(!element?.sourceMap || element.sourceMap.resolved !== true) return {editable:false, reason:'source_map_unresolved'}
  if(!validSpan(element.sourceMap.byteSpan)) return {editable:false, reason:'no_byte_span'}
  return {editable:true, reason:null}
}

// Chapters come from the Navigator; table cells from the gutter / SourceMap.
export function acceptSelection(kind, source, id){
  if(!(kind in selectionSources)) return {accepted:false, reason:'unknown_kind'}
  if(selectionSources[kind] !== source) return {accepted:false, reason:'wrong_source'}
  if(typeof id !== 'string' || !id) return {accepted:false, reason:'missing_id'}
  return {accepted:true, selection:{kind, id, source}}
}

// Missing facts are reported as 'unknown', never filled in.
export function shellModel(input = {}){
  const tab = tabs.some(t => t.id === input.tab) ? input.tab : 'source'
  const draft = draftStates.includes(input.draftState) ? input.draftState : 'unknown'
  const readOnly = !editingStates.has(draft)
  const rightKind = rightKinds.has(input.rightKind) ? input.rightKind : 'unknown'
  return {
    tab, readOnly, draft, rightKind,
    version: input.snapshotId ? String(input.snapshotId) : 'unknown',
    editability: draft === 'unknown' ? 'unknown' : readOnly ? 'read_only' : 'editable',
    toolbar: readOnly ? [] : toolbarActions.map(a => a.id),
    inspector: false
  }
}

function renderPanes(doc, root, model, input, handlers){
  const panes = doc.createElement('div')
  panes.dataset.panes = ''
  const left = doc.createElement('div')
  left.dataset.pane = 'left'
  for(const element of input.elements ?? []){
    const row = doc.createElement('div')
    row.dataset.elementId = String(element.id)
    row.dataset.kind = element.kind ?? 'text'
    const verdict = elementEditability(element, model)
    row.dataset.editable = String(verdict.editable)
    if(verdict.reason) row.dataset.reason = verdict.reason
    row.textContent = element.text ?? ''
    if(element.kind === 'table_cell' && handlers.select){
      row.addEventListener('click', () => handlers.select('table_cell', 'gutter', element.id))
    }
    left.append(row)
  }
  const right = doc.createElement('div')
  right.dataset.pane = 'right'
  right.dataset.kind = model.rightKind
  const part = (parent, name, text) => {
    const el = doc.createElement('div')
    el.dataset[name] = ''
    el.textContent = text
    parent.append(el)
    return el
  }
  const list = v => Array.isArray(v) ? (v.length ? v.join(', ') : 'なし') : 'unknown'
  if(model.rightKind === 'diff'){
    const d = input.diff
    right.dataset.diff = ''
    if(!d) right.textContent = 'unknown'
    else {
      part(right, 'old', `旧: ${d.oldText}`)
      part(right, 'candidate', `候補: ${d.candidate}`)
      part(right, 'requirements', `要求: ${list(d.requirements)}`)
      part(right, 'anchors', `アンカー: ${list(d.anchors)}`)
      part(right, 'patterns', `パタン: ${list(d.patterns)}`)
    }
  } else if(model.rightKind === 'merge'){
    const t = input.threeWay
    right.dataset.merge = ''
    if(!t) right.textContent = 'unknown'
    else {
      right.dataset.autoMerge = 'false'
      part(right, 'base', `旧版: ${t.base ?? 'unknown'}`)
      part(right, 'theirs', `現行原本: ${t.theirs ?? 'unknown'}`)
      part(right, 'mine', `自分の候補: ${t.mine ?? 'unknown'}`)
      part(right, 'notice', '原本digestが変化しました。自動mergeはしません。')
    }
  } else {
    right.textContent = model.rightKind === 'unknown' ? 'unknown' : (input.rightText ?? 'unknown')
  }
  panes.append(left, right)
  root.append(panes)
}

export function renderSpecEditorShell(doc, host, input = {}, handlers = {}){
  const model = shellModel(input)
  const root = doc.createElement('div')
  root.dataset.specEditorShell = ''
  root.dataset.tab = model.tab
  const header = doc.createElement('div')
  header.setAttribute('role', 'tablist')
  for(const tab of tabs){
    const button = doc.createElement('button')
    button.setAttribute('role', 'tab')
    button.dataset.tab = tab.id
    button.setAttribute('aria-selected', String(tab.id === model.tab))
    button.textContent = tab.label
    header.append(button)
  }
  const status = (name, text) => {
    const el = doc.createElement('span')
    el.dataset[name] = ''
    el.textContent = text
    header.append(el)
  }
  status('version', '版 ' + model.version)
  status('editability', model.editability)
  status('draft', 'Draft ' + model.draft)
  root.append(header)
  if(model.toolbar.length){
    const bar = doc.createElement('div')
    bar.dataset.editToolbar = ''
    for(const action of toolbarActions){
      const button = doc.createElement('button')
      button.dataset.action = action.id
      button.textContent = action.label
      if(handlers.action) button.addEventListener('click', () => handlers.action(action.id))
      bar.append(button)
    }
    root.append(bar)
  }
  renderPanes(doc, root, model, input, handlers)
  host.replaceChildren(root)
  return model
}

// Mounts the shell as a CompareWorkspace viewer and wires toolbar and selection to a real editor.
export function mountSpecEditor(doc, host, {editor, elements = [], snapshotId, tab = 'source', rightKind = 'rtl', rightText, impact, check, onSelect, newOp, currentDigest, baseText, currentText}){
  let right = rightKind, diff = null, merge = null, lastSelection = null, lastError = null
  const draw = () => renderSpecEditorShell(doc, host, {
    tab, snapshotId, rightKind: right, rightText, elements, diff, threeWay: merge, draftState: editor.state
  }, {select, action})
  function select(kind, source, id){
    const r = acceptSelection(kind, source, id)
    if(r.accepted){ lastSelection = r.selection; onSelect?.(r.selection) }
    return r
  }
  function action(id){
    lastError = null
    try {
      const sel = elements.find(e => lastSelection && String(e.id) === lastSelection.id)
      if(id === 'undo') editor.undo()
      else if(id === 'redo') editor.redo()
      else if(id === 'diff'){
        const op = editor.draft.operations.at(-1)
        const t = typeof currentDigest === 'string'
          ? threeWay({base: baseText, theirs: currentText, mine: op?.replacement, baseDigest: editor.draft.baseDigest, currentDigest})
          : {conflict: false}
        if(t.conflict){ right = 'merge'; merge = t }
        else { right = 'diff'; merge = null; diff = diffView({oldText: sel?.text ?? '', candidate: op?.replacement ?? '', impact: impact ?? {}}) }
      }
      else if(id === 'validate') return editor.validate(check ?? (async () => ({ok:false, diagnostics:['check_unavailable']}))).then(draw)
      else if(id === 'add' || id === 'delete'){
        if(!sel || !elementEditability(sel, {readOnly: false}).editable) throw Error('編集可能な要素を選択してください')
        const span = sel.sourceMap.byteSpan
        const op = id === 'delete' ? {id: 'op' + (editor.draft.revision + 1), kind: 'delete_span', range: span} : newOp?.(sel)
        if(!op) throw Error('追加内容が未指定です')
        editor.apply(op)
      }
    } catch(e){ lastError = e.message }
    draw()
  }
  draw()
  return {select: (k, s, i) => { const r = select(k, s, i); draw(); return r }, action, redraw: draw,
    get error(){ return lastError }, get selection(){ return lastSelection }}
}

export const STATES=['read_only','editing','dirty','validating','review_ready','submitted','conflict','discarded']
const ALLOWED={
  read_only:['editing'],
  editing:['dirty','discarded'],
  dirty:['dirty','validating','discarded'],
  validating:['review_ready','dirty','conflict'],
  review_ready:['submitted','dirty','conflict','discarded'],
  submitted:['conflict'],
  conflict:['discarded'],
  discarded:[]
}
const KINDS=['replace_span','insert_before','insert_after','delete_span','sidecar_update']

export function createSpecEditor({draftId,artifactId,baseSnapshotId,baseDigest}){
  let state='read_only',revision=0,diagnostics=[],composing=null,saved=null
  let ops=[],redo=[]
  const go=next=>{
    if(!ALLOWED[state].includes(next))throw Error(`遷移不可: ${state}→${next}`)
    state=next
  }
  const overlap=(a,b)=>a.range&&b.range&&a.range.start<b.range.end&&b.range.start<a.range.end
  function push(op){
    if(state!=='editing'&&state!=='dirty'&&state!=='review_ready')throw Error('編集中ではありません: '+state)
    if(!KINDS.includes(op.kind))throw Error('未知のkind: '+op.kind)
    if(op.range&&!(op.range.start<=op.range.end))throw Error('範囲が不正です')
    if(ops.some(o=>overlap(o,op)))throw Error('重複範囲の編集は拒否します')
    ops.push(op);redo=[];revision++
    if(state!=='dirty')go('dirty')
  }
  return {
    get state(){return state},
    get draft(){return {draftId,artifactId,baseSnapshotId,baseDigest,revision,operations:[...ops],diagnostics:[...diagnostics],status:state}},
    startEdit(){go('editing')},
    apply(op){
      if(composing){composing.push(op);return}
      push(op)
    },
    compositionStart(){composing=[]},
    compositionEnd(){
      const group=composing;composing=null
      if(!group?.length)return
      push({...group[group.length-1],id:group[0].id,range:group[0].range,children:group})
    },
    undo(){
      if(composing||!ops.length||!['editing','dirty','review_ready'].includes(state))return false
      redo.push(ops.pop());revision++;if(state==='review_ready')go('dirty');return true
    },
    redo(){
      if(composing||!redo.length||!['editing','dirty','review_ready'].includes(state))return false
      ops.push(redo.pop());revision++;if(state==='review_ready')go('dirty');return true
    },
    save(){saved=JSON.stringify(ops);return {draftId,canonicalChanged:false}},
    get isUnsaved(){return ops.length>0&&JSON.stringify(ops)!==saved},
    close(choice){
      if(!this.isUnsaved)return {closed:true,kept:ops.length}
      if(choice==='save'){this.save();return {closed:true,kept:ops.length}}
      if(choice==='discard'){this.discard();return {closed:true,kept:0}}
      if(choice==='cancel'||choice===undefined)return {closed:false,kept:ops.length}
      throw Error('選択は save/discard/cancel のいずれかです')
    },
    discard(){go('discarded');ops=[];redo=[]},
    async validate(check){
      if(composing)throw Error('IME確定前は検査できません')
      go('validating')
      let r
      try{r=await check(this.draft)}catch(e){go('dirty');throw e}
      if(r.status===409){diagnostics=[];go('conflict');return state}
      diagnostics=r.diagnostics??[]
      go(r.ok&&!diagnostics.length?'review_ready':'dirty')
      return state
    },
    async submit(send){
      if(state!=='review_ready')throw Error('検査済みではありません')
      const r=await send(this.draft)
      if(r.status===409){go('conflict');return state}
      if(r.ok===false||r.status>=400)throw Error('レビュー依頼の保存に失敗しました')
      go('submitted');return state
    }
  }
}

// A response is shown only if it was requested for the version still current and is the newest request.
export function createResponseGate(initialSnapshotId){
  let current=initialSnapshotId,seq=0
  return {
    get snapshotId(){return current},
    setVersion(id){current=id},
    request(){return {snapshotId:current,seq:++seq}},
    accept(ticket){
      if(!ticket||ticket.snapshotId!==current)return {accepted:false,reason:'stale_version'}
      if(ticket.seq!==seq)return {accepted:false,reason:'superseded'}
      return {accepted:true}
    }
  }
}

// Original <-> related artifact jumps with a selection history. Missing links are reported, not guessed.
export function createNavigator(links=[]){
  let history=[],index=-1
  const visit=entry=>{history=history.slice(0,index+1);history.push(entry);index=history.length-1;return {ok:true,...entry}}
  return {
    get current(){return index>=0?history[index]:null},
    select(side,id){return visit({side,id})},
    jump(){
      const cur=history[index]
      if(!cur)return {ok:false,reason:'no_selection'}
      const link=links.find(l=>cur.side==='source'?l.sourceId===cur.id:l.artifactId===cur.id)
      if(!link)return {ok:false,reason:'no_link'}
      return cur.side==='source'?visit({side:'artifact',id:link.artifactId}):visit({side:'source',id:link.sourceId})
    },
    back(){if(index<=0)return {ok:false,reason:'no_history'};index--;return {ok:true,...history[index]}},
    forward(){if(index>=history.length-1)return {ok:false,reason:'no_history'};index++;return {ok:true,...history[index]}}
  }
}

export function diffView({oldText,candidate,impact={}}){
  const pick=k=>Array.isArray(impact[k])?impact[k]:'unknown'
  return {oldText,candidate,requirements:pick('requirements'),anchors:pick('anchors'),patterns:pick('patterns')}
}

export function threeWay({base,theirs,mine,baseDigest,currentDigest}){
  if(baseDigest===currentDigest)return {conflict:false}
  return {conflict:true,autoMerge:false,base,theirs,mine}
}
