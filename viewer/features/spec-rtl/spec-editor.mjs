import {mountStructuredPreview,findStructuredBlock} from './structured-edit-preview.mjs'
import {decodeSpecDraft} from './spec-editor-setup.mjs'
import {threeWayChanges} from './three-way-diff.mjs'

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
// Native text inputs and IME composition retain their own undo stack.
export function draftHistoryShortcut(event){
  const target=event.target,tag=String(target?.tagName||'').toUpperCase()
  if(event.defaultPrevented||event.isComposing||event.keyCode===229||event.altKey||
    event.getModifierState?.('AltGraph')||target?.isContentEditable||
    ['INPUT','TEXTAREA','SELECT'].includes(tag)||!(event.ctrlKey||event.metaKey))return null
  const key=String(event.key).toLowerCase()
  if(key==='z')return event.shiftKey?'redo':'undo'
  if(key==='y'&&!event.shiftKey&&event.ctrlKey&&!event.metaKey)return 'redo'
  return null
}
export const draftStates = Object.freeze(['read_only','editing','dirty','validating','review_ready','submitted','conflict','discarded'])
const rightKinds = new Set(['rtl','pattern','diff','merge','requirements'])
const editingStates = new Set(['editing','dirty','review_ready'])
const selectionSources = {chapter:'navigator',table_cell:'gutter',anchor:'gutter'}

const validSpan = span => !!span && Number.isSafeInteger(span.start) && Number.isSafeInteger(span.end) &&
  span.start >= 0 && span.end > span.start

// Preserve gaps and whitespace in the canonical UTF-8 source. Invalid mappings remain read-only.
export function mapSourceElements(sourceText, elements, baseOffset=0){
  if(typeof sourceText!=='string')return {elements,segments:null}
  const bytes=new TextEncoder().encode(sourceText), decoder=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true})
  const mapped=elements.map(e=>({...e,sourceMap:{...e.sourceMap}})), segments=[]
  const ordered=mapped.filter(e=>e.sourceMap.resolved===true&&validSpan(e.sourceMap.byteSpan))
    .sort((a,b)=>a.sourceMap.byteSpan.start-b.sourceMap.byteSpan.start)
  let group=[], groupEnd=-1
  const finish=()=>{if(group.length>1)for(const e of group)e.sourceMap.resolved=false}
  for(const e of ordered){
    const s=e.sourceMap.byteSpan
    if(s.start>=groupEnd){finish();group=[];groupEnd=-1}
    group.push(e);groupEnd=Math.max(groupEnd,s.end)
  }
  finish()
  let end=baseOffset
  for(const e of ordered){
    if(!e.sourceMap.resolved)continue
    const s=e.sourceMap.byteSpan
    try{
      if(s.start<end||s.end>baseOffset+bytes.length)throw Error('range')
      const text=decoder.decode(bytes.slice(s.start-baseOffset,s.end-baseOffset))
      const gap=decoder.decode(bytes.slice(end-baseOffset,s.start-baseOffset))
      if(gap)segments.push({text:gap})
      segments.push({text,element:e});end=s.end
    }catch{e.sourceMap.resolved=false}
  }
  segments.push({text:decoder.decode(bytes.slice(end-baseOffset))})
  return {elements:mapped,segments}
}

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
  const mapped=input.sourceMapping??mapSourceElements(input.sourceText,input.elements??[],input.sourceBaseOffset??0)
  if(left.style)left.style.whiteSpace='pre-wrap'
  for(const segment of mapped.segments??mapped.elements.map(element=>({element,text:element.text}))){
    const element=segment.element
    if(!element){const gap=doc.createElement('span');gap.textContent=segment.text;left.append(gap);continue}
    const row = doc.createElement(mapped.segments?'span':'div')
    row.dataset.elementId = String(element.id)
    row.dataset.kind = element.kind ?? 'text'
    const verdict = elementEditability(element, model)
    row.dataset.editable = String(verdict.editable)
    if(verdict.reason) row.dataset.reason = verdict.reason
    row.textContent = segment.text ?? ''
    if(handlers.select && element.sourceMap?.resolved && validSpan(element.sourceMap.byteSpan)){
      row.tabIndex=0
      row.setAttribute('role','button')
      row.setAttribute('aria-pressed',String(String(element.id)===input.selectedId))
      const select=()=>{
        const result=handlers.select('anchor', 'gutter', String(element.id))
        if(result.accepted){
          left.querySelectorAll?.('[aria-pressed]').forEach(node=>node.setAttribute('aria-pressed','false'))
          row.setAttribute('aria-pressed','true')
          if(model.rightKind==='requirements')showRequirements(element)
        }
      }
      row.addEventListener?.('click', select)
      row.addEventListener?.('keydown',event=>{
        if(event.key==='Enter'||event.key===' '){event.preventDefault();select()}
      })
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
  function showRequirements(element){
    right.replaceChildren()
    const records=element?.relatedRequirements
    const heading=doc.createElement('h3');heading.textContent='選択原文の関連要求';right.append(heading)
    if(!records?.length){
      const empty=doc.createElement('p');empty.textContent='選択した原文に対応する要求はありません。';right.append(empty);return
    }
    for(const record of records){
      const item=doc.createElement('section'), title=doc.createElement('strong'), body=doc.createElement('pre')
      title.textContent=[record.id,record.title].filter(Boolean).join(' · ')
      body.style.whiteSpace='pre-wrap'
      body.textContent=JSON.stringify(record,null,2)
      item.append(title,body);right.append(item)
    }
  }
  if(input.editing){
    right.dataset.inlineEdit=''
    const label=doc.createElement('label'), field=doc.createElement('textarea')
    label.textContent='選択した原文の置換候補'
    field.rows=10;field.value=input.editing.text
    field.addEventListener?.('input',()=>handlers.editText?.(field.value))
    field.addEventListener?.('compositionstart',()=>handlers.composition?.(true))
    field.addEventListener?.('compositionend',()=>{handlers.editText?.(field.value);handlers.composition?.(false)})
    label.append(field);right.append(label)
    if(input.editing.structured){
      const hadBlock=!!findStructuredBlock(field.value)
      mountStructuredPreview(doc,right,input.editing.structured,rendered=>{
        if(input.editing.composing)return
        const block=findStructuredBlock(field.value)
        if(hadBlock&&!block)throw Error('構造化メモの位置が変わりました。編集欄を確認してください。')
        if(block)field.value=field.value.slice(0,block.start)+rendered+field.value.slice(block.end)
        else field.value+=(field.value?'\n\n':'')+rendered
        handlers.editText?.(field.value)
      })
    }
    for(const [caption,fn] of [['Draft に反映',handlers.applyEdit],['取消',handlers.cancelEdit]]){
      const button=doc.createElement('button');button.textContent=caption
      button.addEventListener?.('click',fn);right.append(button)
    }
  } else if(model.rightKind === 'requirements'){
    showRequirements(input.selectedElement)
  } else if(model.rightKind === 'diff'){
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
      part(right, 'notice', '原本の版が変化しました。差分を確認してください。自動統合は行いません。')
      const changes=threeWayChanges(t.base,t.theirs,t.mine)
      if(!changes){
        part(right, 'base', `旧版: ${t.base ?? 'unknown'}`)
        part(right, 'theirs', `現行原本: ${t.theirs ?? 'unknown'}`)
        part(right, 'mine', `自分の候補: ${t.mine ?? 'unknown'}`)
      }else if(!changes.length)part(right,'unchanged','表示範囲の本文に差分はありません。')
      else{
        let shown=0
        const more=doc.createElement('button')
        more.type='button';more.textContent='次の差分を表示'
        function appendChanges(){
          for(const change of changes.slice(shown,shown+50)){
            const labels={same:'両方同じ変更',draft:'下書きのみ',current:'現行版のみ',conflict:'両方に変更'}
            const card=doc.createElement('section')
            card.dataset.changeState=change.state
            part(card,'heading',`L${change.startLine}–${change.endLine} · ${labels[change.state]}${change.coarse?' · 全体比較':''}`)
            for(const [key,label] of [['base','旧版'],['current','現行原本'],['draft','自分の候補']]){
              const title=doc.createElement('strong'),text=doc.createElement('pre')
              title.textContent=label;text.textContent=change[key];card.append(title,text)
            }
            right.insertBefore(card,more)
          }
          shown=Math.min(changes.length,shown+50)
          more.hidden=shown>=changes.length
        }
        right.append(more);more.addEventListener('click',appendChanges);appendChanges()
      }
    }
  } else {
    right.textContent = model.rightKind === 'unknown' ? 'unknown' : (input.rightText ?? 'unknown')
  }
  if(!input.editing&&handlers.showRelated&&model.rightKind!=='requirements'){
    const button=doc.createElement('button');button.type='button';button.textContent='選択原文の関連要求を表示'
    button.addEventListener?.('click',handlers.showRelated);right.append(button)
  }
  panes.append(left, right)
  root.append(panes)
}

export function renderSpecEditorShell(doc, host, input = {}, handlers = {}){
  const model = shellModel(input)
  const root = doc.createElement('div')
  root.dataset.specEditorShell = ''
  root.dataset.tab = model.tab
  root.addEventListener?.('keydown',event=>{
    const action=draftHistoryShortcut(event)
    if(!action||!handlers.historyShortcut?.(action))return
    event.preventDefault();event.stopPropagation()
  })
  const header = doc.createElement('div')
  header.setAttribute('role', 'tablist')
  for(const tab of tabs){
    const button = doc.createElement('button')
    button.setAttribute('role', 'tab')
    button.dataset.tab = tab.id
    button.setAttribute('aria-selected', String(tab.id === model.tab))
    button.textContent = tab.label
    button.addEventListener?.('click',()=>handlers.tab?.(tab.id))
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
  if(input.error){
    const message=doc.createElement('p')
    message.setAttribute('role','alert');message.textContent=input.error
    root.append(message)
  }
  if(model.toolbar.length){
    const bar = doc.createElement('div')
    bar.dataset.editToolbar = ''
    for(const action of toolbarActions){
      const button = doc.createElement('button')
      button.dataset.action = action.id
      if(action.id==='undo'||action.id==='redo'){
        button.disabled=input.historyAvailable?.[action.id]===false
        button.title=action.id==='undo'?'Draft を元に戻す (Ctrl+Z)':'Draft をやり直す (Ctrl+Shift+Z)'
      }
      button.textContent = action.id==='add'&&input.canEditSource?'原文を編集':action.label
      if(handlers.action) button.addEventListener('click', () => handlers.action(action.id))
      bar.append(button)
    }
    root.append(bar)
  }
  if(handlers.revealAnchor&&input.draftOperations?.length){
    const label=doc.createElement('label'),select=doc.createElement('select'),button=doc.createElement('button')
    label.textContent='Draft の編集箇所 '
    for(const op of input.draftOperations){
      if(!op.targetAnchorRef)continue
      const option=doc.createElement('option');option.value=op.targetAnchorRef
      option.textContent=op.targetAnchorRef+' · '+op.kind;select.append(option)
    }
    button.textContent='原文へ移動'
    button.addEventListener('click',()=>{if(select.value)handlers.revealAnchor(select.value)})
    label.append(select,button);root.append(label)
  }
  if(handlers.restoreDraft&&input.draftState==='editing'&&!input.editing){
    const label=doc.createElement('label'),file=doc.createElement('input')
    label.textContent='保存した Draft を再開 '
    file.type='file';file.accept='.json,application/json'
    file.addEventListener('change',()=>{if(file.files[0])handlers.restoreDraft(file.files[0])})
    label.append(file);root.append(label)
  }
  renderPanes(doc, root, model, input, handlers)
  host.replaceChildren(root)
  return model
}

// Explicitly retained drafts are tab-local and scoped to the workspace.
// Storage failures never replace or evict an existing draft.
// Autosave is explicitly enabled by the caller. Only committed editor
// operations are observed; unfinished IME input never enters the draft.
export function createDraftAutosave(editor,{write,remove,onStatus=()=>{},delay=500}={}){
  let enabled=false,timer=null,disposed=false,owned=false
  function flush(){
    if(timer!==null){clearTimeout(timer);timer=null}
    if(!enabled||disposed)return false
    const draft=editor.draft
    let ok=false
    try{
      if(draft.operations.length){ok=write(draft);if(ok)owned=true}
      else {ok=!owned||remove();if(ok)owned=false}
    }catch{}
    onStatus(ok?'saved':'failed')
    return ok
  }
  const unsubscribe=editor.subscribe(()=>{
    if(!enabled||disposed)return
    if(timer!==null)clearTimeout(timer)
    onStatus('pending');timer=setTimeout(flush,delay)
  })
  return {enable(value){
    if(disposed)return false
    enabled=value===true
    if(!enabled&&timer!==null){clearTimeout(timer);timer=null}
    return enabled?flush():true
  },flush,dispose(){
    if(timer!==null){clearTimeout(timer);timer=null}
    disposed=true;enabled=false;unsubscribe()
  }}
}

export function createSessionSpecDrafts({maxEntries=8,maxBytes=2_000_000,storage=null,scope=null}={}){
  const entries=new Map()
  const key=scope=>JSON.stringify([scope.projectId,scope.profileId,scope.snapshotId,scope.instanceId??null,scope.artifactId])
  const prefix='sael:spec-editor-drafts:v1:'
  const storageKey=scope?prefix+JSON.stringify([scope.projectId,scope.profileId,scope.snapshotId,scope.instanceId??null]):null
  const encode=value=>JSON.stringify(value)
  const size=value=>new TextEncoder().encode(value).length
  const valid=(id,draft)=>{
    try{
      const parts=JSON.parse(id)
      return Array.isArray(parts)&&parts.length===5&&(!scope||
        parts[0]===scope.projectId&&parts[1]===scope.profileId&&parts[2]===scope.snapshotId&&parts[3]===(scope.instanceId??null))&&
        typeof parts[4]==='string'&&draft?.artifactId===parts[4]&&draft.baseSnapshotId===parts[2]&&
        Array.isArray(draft.operations)&&size(encode(draft))<=maxBytes
    }catch{return false}
  }
  try{
    const raw=storageKey&&storage?.getItem(storageKey)
    if(raw&&raw.length<=maxBytes*maxEntries+4096){
      const rows=JSON.parse(raw)
      if(Array.isArray(rows))for(const [id,draft] of rows.slice(0,maxEntries))
        if(valid(id,draft))entries.set(id,draft)
    }
  }catch{}
  function persist(next){
    try{if(storageKey&&storage)storage.setItem(storageKey,encode([...next]));return true}
    catch{return false}
  }
  return {
    has(scope){return entries.has(key(scope))},
    // Other snapshots have separate storage keys. Offer recovery only within
    // the same project, profile and instance; callers must revalidate anchors.
    previous(scope){
      if(!storage||!scope?.artifactId)return []
      const found=[]
      try{
        for(let i=0;i<Math.min(storage.length,1000)&&found.length<maxEntries;i++){
          const id=storage.key(i)
          if(!id?.startsWith(prefix))continue
          let parts
          try{parts=JSON.parse(id.slice(prefix.length))}catch{continue}
          if(!Array.isArray(parts)||parts.length!==4||parts[0]!==scope.projectId||
            parts[1]!==scope.profileId||parts[2]===scope.snapshotId||parts[3]!==(scope.instanceId??null))continue
          const raw=storage.getItem(id)
          if(!raw||raw.length>maxBytes*maxEntries+4096)continue
          let rows
          try{rows=JSON.parse(raw)}catch{continue}
          if(!Array.isArray(rows))continue
          for(const row of rows.slice(0,maxEntries)){
            if(!Array.isArray(row)||row.length!==2)continue
            const [entryKey,draft]=row
            let entry
            try{entry=JSON.parse(entryKey)}catch{continue}
            if(!Array.isArray(entry)||entry.length!==5||entry[0]!==parts[0]||entry[1]!==parts[1]||
              entry[2]!==parts[2]||entry[3]!==parts[3]||entry[4]!==scope.artifactId||
              draft?.artifactId!==scope.artifactId||draft.baseSnapshotId!==parts[2]||
              !Array.isArray(draft.operations)||size(encode(draft))>maxBytes)continue
            found.push({snapshotId:parts[2],draft:structuredClone(draft)})
            if(found.length>=maxEntries)break
          }
        }
      }catch{}
      return found
    },
    list(){
      return [...entries].map(([id,draft])=>({artifactId:JSON.parse(id)[4],
        revision:draft.revision,operationCount:draft.operations.length}))
    },
    read(scope){const value=entries.get(key(scope));return value?structuredClone(value):null},
    write(scope,draft){
      if(!scope.projectId||!scope.profileId||!scope.snapshotId||!scope.artifactId||
        draft?.artifactId!==scope.artifactId||draft.baseSnapshotId!==scope.snapshotId)return false
      const id=key(scope),encoded=encode(draft)
      if(size(encoded)>maxBytes||(!entries.has(id)&&entries.size>=maxEntries)||!valid(id,draft))return false
      const next=new Map(entries);next.set(id,JSON.parse(encoded))
      if(!persist(next))return false
      entries.set(id,next.get(id));return true
    },
    remove(scope){
      const next=new Map(entries);next.delete(key(scope))
      if(!persist(next))return false
      entries.delete(key(scope));return true
    },
    clear(){
      entries.clear()
      try{
        if(storage){
          const keys=[]
          for(let i=0;i<storage.length;i++){const id=storage.key(i);if(id?.startsWith(prefix))keys.push(id)}
          for(const id of keys)storage.removeItem(id)
        }
      }catch{}
    }
  }
}

// Restore only into a clean editor after rechecking the current source anchors.
export async function restoreSpecDraft(editor,saved,check){
  const current=editor.draft
  if(editor.state!=='editing'||current.operations.length)throw Error('空の編集画面で再開してください')
  if(!saved||saved.artifactId!==current.artifactId||saved.baseSnapshotId!==current.baseSnapshotId||
    saved.baseDigest!==current.baseDigest)throw Error('Draft の対象または版が一致しません')
  if(!Array.isArray(saved.operations)||!saved.operations.length||saved.operations.length>1000)
    throw Error('Draft の編集内容が不正です')
  const operations=saved.operations.map((op,i)=>{
    if(!op||!['replace_span','insert_before','insert_after','delete_span'].includes(op.kind)||
      !validSpan(op.range)||typeof op.targetAnchorRef!=='string'||!op.targetAnchorRef||
      !/^[a-f0-9]{64}$/.test(op.expectedOldDigest??'')||
      (op.kind!=='delete_span'&&typeof op.replacement!=='string'))
      throw Error('Draft の編集範囲が不正です')
    return {id:'draft:op-'+(i+1),kind:op.kind,range:{start:op.range.start,end:op.range.end},
      targetAnchorRef:op.targetAnchorRef,expectedOldDigest:op.expectedOldDigest,
      ...(op.kind==='delete_span'?{}:{replacement:op.replacement}),
      affectedEntityRefs:Array.isArray(op.affectedEntityRefs)?op.affectedEntityRefs.filter(x=>typeof x==='string'):[]}
  })
  const ranges=operations.map(op=>op.range).sort((a,b)=>a.start-b.start)
  if(ranges.some((r,i)=>i>0&&r.start<ranges[i-1].end))throw Error('Draft の編集範囲が重複しています')
  const result=await check({...current,operations})
  if(result.status===409)throw Error('原文の版が変わりました。Draft を再確認してください')
  if(result.ok!==true||result.diagnostics?.length)throw Error('原文アンカーの検査に失敗しました')
  if(editor.state!=='editing'||editor.draft.revision!==current.revision||editor.draft.operations.length)
    throw Error('検査中に編集状態が変わりました')
  for(const op of operations)editor.apply(op)
  return editor.draft
}

// Mounts the shell as a CompareWorkspace viewer and wires toolbar and selection to a real editor.
export function mountSpecEditor(doc, host, {editor, elements = [], snapshotId, tab = 'source', rightKind = 'rtl', rightText, impact, check, prepareRebase, onSelect, newOp, currentDigest, baseText, currentText, sourceText, views, sourceBaseOffset=0,onRevealAnchor}){
  let right = rightKind, diff = null, merge = null, lastSelection = null, lastError = null, editing=null
  const mappings=new Map()
  const currentMapping=()=>{
    if(!mappings.has(tab))mappings.set(tab,mapSourceElements(sourceText,views?.[tab]??elements,sourceBaseOffset))
    return mappings.get(tab)
  }
  const currentElements=()=>currentMapping().elements
  const sourceSlice=range=>{
    const bytes=new TextEncoder().encode(sourceText)
    const start=range.start-sourceBaseOffset,end=range.end-sourceBaseOffset
    if(start<0||end>bytes.length||end<start)throw Error('編集範囲は表示範囲外です')
    return new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(bytes.slice(start,end))
  }
  function draftSource(){
    const end=sourceBaseOffset+new TextEncoder().encode(sourceText).length
    const ops=editor.draft.operations.filter(op=>op.range?.start>=sourceBaseOffset&&op.range?.end<=end)
    return applyDraftToSource(sourceText,ops,sourceBaseOffset)
  }
  const draw = () => {
    const positions=['left','right'].map(name=>{
      const pane=host.querySelector?.('[data-pane="'+name+'"]')
      return pane?{top:pane.scrollTop,left:pane.scrollLeft,kind:pane.dataset.kind}:null
    })
    const result=renderSpecEditorShell(doc, host, {
    tab, snapshotId, rightKind: right, rightText, elements:currentElements(),
    sourceText:tab==='source'?sourceText:undefined, sourceBaseOffset,
    sourceMapping:tab==='source'?currentMapping():undefined, diff, threeWay: merge, draftState: editor.state,
    selectedId:lastSelection?.id,selectedElement:currentElements().find(e=>String(e.id)===lastSelection?.id),
    editing,error:lastError,canEditSource:typeof sourceText==='string',draftOperations:editor.draft.operations,historyAvailable:editor.historyAvailable
  }, {select, action,historyShortcut:id=>{
    if(editing||!editor.historyAvailable[id])return false
    action(id)
    const next=id==='undo'?'redo':'undo'
    const focus=host.querySelector?.('[data-action="'+id+'"]:not(:disabled)')||
      host.querySelector?.('[data-action="'+next+'"]:not(:disabled)')
    focus?.focus()
    return true
  },revealAnchor:onRevealAnchor, tab:id=>{
    if(editing&&id!==tab){lastError='編集中の原文を Draft に反映するか取り消してください。';draw();return}
    tab=id;lastSelection=null;draw()
  },
    showRelated:()=>{right='requirements';draw()},
    restoreDraft:typeof check==='function'?async file=>{
      try{
        if(file.size>2_000_000)throw Error('Draft ファイルが大きすぎます')
        let saved=decodeSpecDraft(JSON.parse(await file.text()),check.profileId)
        if(saved.baseSnapshotId!==editor.draft.baseSnapshotId||saved.baseDigest!==editor.draft.baseDigest){
          if(!prepareRebase)throw Error('Draft の対象または版が一致しません')
          const candidate=await prepareRebase(saved)
          const moved=candidate.operations.filter((op,i)=>op.range.start!==saved.operations[i].range.start||
            op.range.end!==saved.operations[i].range.end).length
          if(!globalThis.confirm?.('原文が同一のアンカー '+candidate.operations.length+' 件を現行版へ再適用しますか？\n位置変更 '+moved+' 件'))return
          saved=candidate
        }
        await restoreSpecDraft(editor,saved,async draft=>{
          const result=await check(draft)
          if(editing)throw Error('原文の編集中です。反映または取消の後に再開してください')
          return result
        })
        lastError=null
      }catch(error){lastError=error.message}
      draw()
    }:null,
    editText:value=>{if(editing)editing.text=value},
    composition:active=>{if(editing)editing.composing=active},
    cancelEdit:()=>{if(editing?.composing)return;editing=null;draw()},
    applyEdit:()=>{
      if(editing?.composing)return
      try{
        if(!editing)throw Error('編集対象がありません')
        const {element,text,original}=editing, map=element.sourceMap
        const existing=editor.draft.operations.find(x=>x.targetAnchorRef===map.anchorRef&&x.kind==='replace_span')
        if(text===original){
          if(existing)editor.remove(existing.id)
          editing=null;lastError=null;draw();return
        }
        const op={id:'draft:op-'+(editor.draft.revision+1),kind:'replace_span',replacement:text,
          range:map.byteSpan,targetAnchorRef:map.anchorRef,expectedOldDigest:map.digest,
          affectedEntityRefs:element.affectedEntityRefs??[]}
        const prior=editor.draft.operations.find(x=>x.targetAnchorRef===map.anchorRef&&x.kind==='replace_span')
        if(prior)editor.amend(prior.id,{...op,id:prior.id})
        else editor.apply(op)
        diff=diffView({oldText:original,candidate:text,impact:element.impact??impact??{}})
        editing=null;right='diff';lastError=null
      }catch(error){lastError=error.message}
      draw()
    }})
    for(const [i,name] of ['left','right'].entries()){
      const pane=host.querySelector?.('[data-pane="'+name+'"]'), previous=positions[i]
      if(pane&&previous&&previous.kind===pane.dataset.kind){
        pane.scrollTop=previous.top;pane.scrollLeft=previous.left
      }
    }
    return result
  }
  function select(kind, source, id){
    if(editing){lastError='編集中の原文を Draft に反映するか取り消してください。';return {accepted:false,reason:'pending_edit'}}
    const r = acceptSelection(kind, source, id)
    if(r.accepted){ lastSelection = r.selection; onSelect?.(r.selection) }
    return r
  }
  function action(id){
    if(editor.state==='validating'){lastError='検査中です。';return}
    if(editing){lastError='編集中の原文を Draft に反映するか取り消してください。';draw();return}
    lastError = null
    try {
      const sel = currentElements().find(e => lastSelection && String(e.id) === lastSelection.id)
      if(id === 'undo' || id === 'redo'){
        if(id==='undo')editor.undo()
        else editor.redo()
        diff=null;merge=null;right='diff'
        const remaining=editor.draft.operations
        const selected=sel?remaining.find(op=>op.targetAnchorRef===sel.sourceMap?.anchorRef):remaining.at(-1)
        if(selected){action('diff');return}
      }
      else if(id === 'diff'){
        const op = sel ? editor.draft.operations.find(item=>item.targetAnchorRef===sel.sourceMap?.anchorRef) : editor.draft.operations.at(-1)
        if(!op)throw Error('差分を表示する Draft 編集を選択してください')
        const t = typeof currentDigest === 'string'
          ? threeWay({base: baseText??sourceText, theirs: currentText, mine: typeof sourceText==='string'
            ? draftSource() : op.replacement, baseDigest: editor.draft.baseDigest, currentDigest})
          : {conflict: false}
        if(t.conflict){ right = 'merge'; merge = t }
        else {
          if(op.range&&op.range.start<sourceBaseOffset)throw Error('編集対象の原文範囲を開いてください。')
          const original=typeof sourceText==='string'&&op.range
            ? sourceSlice(op.range)
            : sel?.text??''
          const hasSource=typeof sourceText==='string'
          const candidate=op.kind==='delete_span'?'':hasSource&&op.kind==='insert_before'?(op.replacement??'')+original:
            hasSource&&op.kind==='insert_after'?original+(op.replacement??''):op.replacement??''
          const target=currentElements().find(e=>e.sourceMap?.anchorRef===op.targetAnchorRef)
          right='diff'; merge=null; diff=diffView({oldText:original,candidate,impact:target?.impact??impact??{}})
        }
      }
      else if(id === 'validate') {
        let response
        const validation=editor.validate(async draft=>{
          response=await (check ?? (async () => ({ok:false, diagnostics:['check_unavailable']})))(draft)
          return response
        })
        draw()
        return validation
        .then(state=>{
          if(state==='conflict'){
            right='merge'
            merge={base:baseText??sourceText,theirs:response?.currentText??currentText,
              mine:typeof sourceText==='string'?draftSource():'unknown'}
          }
          draw()
        }).catch(error=>{lastError=error.message;draw()})
      }
      else if(id==='add'&&typeof sourceText==='string'){
        if(!sel||!elementEditability(sel,{readOnly:false}).editable||
          !/^[a-f0-9]{64}$/.test(sel.sourceMap.digest??'')||!sel.sourceMap.anchorRef)
          throw Error('編集可能な原文を選択してください')
        const span=sel.sourceMap.byteSpan
        const original=sourceSlice(span)
        const prior=editor.draft.operations.find(x=>x.targetAnchorRef===sel.sourceMap.anchorRef&&x.kind==='replace_span')
        const text=prior?.replacement??original, block=findStructuredBlock(text)
        editing={element:sel,text,original,structured:{kind:block?.kind??'REQ',values:block?{[block.kind]:block.values}:{}}}
      }
      else if(id === 'add' || id === 'delete'){
        if(!sel || !elementEditability(sel, {readOnly: false}).editable) throw Error('編集可能な要素を選択してください')
        const span = sel.sourceMap.byteSpan
        const op = id === 'delete' ? {kind: 'delete_span'} : newOp?.(sel)
        if(!op) throw Error('追加内容が未指定です')
        const oldDigest = sel.sourceMap.expectedOldDigest ?? sel.sourceMap.digest ?? op.expectedOldDigest
        if(typeof oldDigest !== 'string' || !/^[a-f0-9]{64}$/.test(oldDigest)) throw Error('原文範囲のdigestが必要です')
        const anchor = sel.sourceMap.anchorRef ?? sel.anchorRef
        if(typeof anchor !== 'string' || !anchor) throw Error('原文アンカーが必要です')
        if(op.range && !((op.range.start === span.start && op.range.end === span.end) ||
          (op.kind === 'insert_before' && op.range.start === span.start && op.range.end === span.start) ||
          (op.kind === 'insert_after' && op.range.start === span.end && op.range.end === span.end)))
          throw Error('選択した原文範囲と編集範囲が一致しません')
        editor.apply({...op, id:'draft:op-' + (editor.draft.revision + 1), range:span,
          targetAnchorRef:anchor, expectedOldDigest:oldDigest,
          affectedEntityRefs:Array.isArray(sel.affectedEntityRefs)?sel.affectedEntityRefs:[]})
      }
    } catch(e){ lastError = e.message }
    draw()
  }
  draw()
  return {select: (k, s, i) => { const r = select(k, s, i); if(r.accepted)draw(); return r }, action, redraw: draw,
    setWindow(payload,focus=null){
      if(editing)return false
      elements=payload.elements;sourceText=payload.sourceText;sourceBaseOffset=payload.window.byteOffset
      mappings.clear()
      views={markdown:elements,structure:elements.map(e=>({...e,
        text:[e.id,...(e.affectedEntityRefs||[])].join(' · ')+'\n'+e.text}))}
      lastSelection=null;diff=null;merge=null;tab='source';right=rightKind
      if(focus&&elements.some(e=>e.id===focus&&e.sourceMap?.resolved))select('anchor','gutter',focus)
      draw()
      if(lastSelection){
        const row=[...(host.querySelectorAll?.('[data-element-id]')??[])].find(e=>e.dataset.elementId===lastSelection.id)
        row?.scrollIntoView?.({block:'nearest',inline:'nearest'})
      }
      return true
    },
    hasPendingEdit:()=>!!editing,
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
  let state='read_only',revision=0,diagnostics=[],composing=null,saved=null,submitting=false
  let ops=[],undo=[],redo=[]
  const listeners=new Set()
  let notificationPending=false
  function changed(){
    revision++
    if(!notificationPending){
      notificationPending=true
      queueMicrotask(()=>{notificationPending=false;for(const listener of listeners)listener()})
    }
  }
  const copy=value=>structuredClone(value)
  const requireIdle=()=>{if(submitting)throw Error('レビュー依頼を保存中です')}
  const go=next=>{
    if(!ALLOWED[state].includes(next))throw Error(`遷移不可: ${state}→${next}`)
    state=next
  }
  const overlap=(a,b)=>a.range&&b.range&&(
    (a.range.start===a.range.end&&b.range.start===b.range.end&&a.range.start===b.range.start)||
    (a.range.start<b.range.end&&b.range.start<a.range.end))
  function push(op){
    requireIdle()
    if(state!=='editing'&&state!=='dirty'&&state!=='review_ready')throw Error('編集中ではありません: '+state)
    if(!KINDS.includes(op.kind))throw Error('未知のkind: '+op.kind)
    if(typeof op.id!=='string'||!op.id||ops.some(o=>o.id===op.id))throw Error('操作 ID が不正または重複しています')
    if(op.range&&(!Number.isSafeInteger(op.range.start)||!Number.isSafeInteger(op.range.end)||
      op.range.start<0||op.range.end<op.range.start))throw Error('範囲が不正です')
    if(['replace_span','delete_span'].includes(op.kind)&&!validSpan(op.range))throw Error('原文範囲が必要です')
    if(ops.some(o=>overlap(o,op)))throw Error('重複範囲の編集は拒否します')
    undo.push([...ops]);ops.push(copy(op));redo=[];changed()
    if(state!=='dirty')go('dirty')
  }
  return {
    get state(){return state},
    subscribe(listener){listeners.add(listener);return ()=>listeners.delete(listener)},
    get historyAvailable(){
      const allowed=!submitting&&!composing&&['editing','dirty','review_ready'].includes(state)
      return {undo:allowed&&undo.length>0,redo:allowed&&redo.length>0}
    },
    get draft(){return {draftId,artifactId,baseSnapshotId,baseDigest,revision,operations:copy(ops),diagnostics:copy(diagnostics),status:state}},
    startEdit(){go('editing')},
    apply(op){
      if(composing){composing.push(op);return}
      push(op)
    },
    amend(id,op){
      requireIdle()
      if(composing||!['dirty','review_ready'].includes(state))throw Error('変更できない状態です')
      const index=ops.findIndex(x=>x.id===id)
      if(index<0||op.id!==id||op.kind!==ops[index].kind||op.targetAnchorRef!==ops[index].targetAnchorRef||
        op.expectedOldDigest!==ops[index].expectedOldDigest||op.range?.start!==ops[index].range?.start||
        op.range?.end!==ops[index].range?.end||typeof op.replacement!=='string')
        throw Error('変更対象が一致しません')
      undo.push([...ops]);ops=ops.map((x,i)=>i===index?copy(op):x);redo=[];changed()
      if(state==='review_ready')go('dirty')
    },
    remove(id){
      requireIdle()
      if(composing||!['dirty','review_ready'].includes(state))throw Error('変更できない状態です')
      if(!ops.some(x=>x.id===id))throw Error('変更対象がありません')
      undo.push([...ops]);ops=ops.filter(x=>x.id!==id);redo=[];changed()
      if(state==='review_ready')go('dirty')
    },
    compositionStart(){requireIdle();composing=[]},
    compositionEnd(){
      const group=composing;composing=null
      if(!group?.length)return
      const first=group[0]
      if(group.some(o=>o.range?.start!==first.range?.start||o.range?.end!==first.range?.end||o.targetAnchorRef!==first.targetAnchorRef))
        throw Error('IMEの原文範囲を確定できません')
      push({...group[group.length-1],id:first.id,range:first.range})
    },
    undo(){
      if(submitting)return false
      if(composing||!undo.length||!['editing','dirty','review_ready'].includes(state))return false
      redo.push([...ops]);ops=undo.pop();changed();if(state==='review_ready')go('dirty');return true
    },
    redo(){
      if(submitting)return false
      if(composing||!redo.length||!['editing','dirty','review_ready'].includes(state))return false
      undo.push([...ops]);ops=redo.pop();changed();if(state==='review_ready')go('dirty');return true
    },
    save(){requireIdle();saved=JSON.stringify(ops);return {draftId,canonicalChanged:false}},
    get isUnsaved(){return JSON.stringify(ops)!==(saved??'[]')},
    close(choice){
      requireIdle()
      if(!this.isUnsaved)return {closed:true,kept:ops.length}
      if(choice==='save'){this.save();return {closed:true,kept:ops.length}}
      if(choice==='discard'){this.discard();return {closed:true,kept:0}}
      if(choice==='cancel'||choice===undefined)return {closed:false,kept:ops.length}
      throw Error('選択は save/discard/cancel のいずれかです')
    },
    discard(){requireIdle();go('discarded');ops=[];undo=[];redo=[]},
    async validate(check){
      if(composing)throw Error('IME確定前は検査できません')
      go('validating')
      let r
      try{r=await check(this.draft)}catch(e){go('dirty');throw e}
      if(r?.status===409){diagnostics=[];go('conflict');return state}
      const malformed=r?.diagnostics!==undefined&&!Array.isArray(r.diagnostics)
      diagnostics=malformed?['検査結果の形式が不正です']:r?.diagnostics??[]
      go(r?.ok===true&&!(r.status>=400)&&!diagnostics.length?'review_ready':'dirty')
      return state
    },
    async submit(send){
      if(state!=='review_ready')throw Error('検査済みではありません')
      requireIdle()
      submitting=true
      try{
        const r=await send(this.draft)
        if(r?.status===409){go('conflict');return state}
        if(!r||r.ok===false||r.status>=400||!(r.ok===true||(r.status>=200&&r.status<300)))
          throw Error('レビュー依頼の保存に失敗しました')
        go('submitted');return state
      }finally{submitting=false}
    }
  }
}

// A response is shown only if it was requested for the version still current and is the newest request.
export function createResponseGate(initialSnapshotId){
  let current=initialSnapshotId,seq=0
  return {
    get snapshotId(){return current},
    setVersion(id){if(current!==id){current=id;seq++}},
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

// Draft ranges are UTF-8 byte offsets in the original document.
export function applyDraftToSource(source, operations, baseOffset=0){
  const bytes=new TextEncoder().encode(source)
  const decoder=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true})
  const ordered=operations.slice().sort((a,b)=>a.range.start-b.range.start)
  const parts=[]
  let offset=0
  for(const op of ordered){
    const start=op.range.start-baseOffset,end=op.range.end-baseOffset
    if(!Number.isSafeInteger(start)||!Number.isSafeInteger(end)||start<offset||end<start||end>bytes.length)
      throw Error('Draft の原文範囲が不正です')
    parts.push(decoder.decode(bytes.slice(offset,start)))
    const original=decoder.decode(bytes.slice(start,end))
    if(op.kind==='insert_before')parts.push(op.replacement??'',original)
    else if(op.kind==='insert_after')parts.push(original,op.replacement??'')
    else if(op.kind==='replace_span')parts.push(op.replacement??'')
    else if(op.kind!=='delete_span')throw Error('未知の Draft 操作です')
    offset=end
  }
  parts.push(decoder.decode(bytes.slice(offset)))
  return parts.join('')
}

export function diffView({oldText,candidate,impact={}}){
  const pick=k=>Array.isArray(impact[k])?impact[k]:'unknown'
  return {oldText,candidate,requirements:pick('requirements'),anchors:pick('anchors'),patterns:pick('patterns')}
}

export function threeWay({base,theirs,mine,baseDigest,currentDigest}){
  if(typeof baseDigest!=='string'||!baseDigest||typeof currentDigest!=='string'||!currentDigest)
    return {conflict:true,autoMerge:false,reason:'digest_unknown',base,theirs,mine}
  if(baseDigest===currentDigest)return {conflict:false}
  return {conflict:true,autoMerge:false,base,theirs,mine}
}
