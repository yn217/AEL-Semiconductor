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
const rightKinds = new Set(['rtl','pattern','diff'])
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

export function renderSpecEditorShell(doc, host, input = {}){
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
      bar.append(button)
    }
    root.append(bar)
  }
  host.replaceChildren(root)
  return model
}
