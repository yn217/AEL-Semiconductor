// Condition assignments are shared only within the same immutable workspace.
const conditionScopes=new Map()
const conditionEvents=new EventTarget()
const scopeKey=snapshot=>JSON.stringify([snapshot?.projectId,snapshot?.snapshotId,
  snapshot?.profileId,snapshot?.instanceId??null])
function scopeState(snapshot){
  if(!snapshot?.projectId||!snapshot?.snapshotId||!snapshot?.profileId)return null
  const key=scopeKey(snapshot)
  if(!conditionScopes.has(key)){
    if(conditionScopes.size>=8)conditionScopes.delete(conditionScopes.keys().next().value)
    conditionScopes.set(key,{enabled:false,selection:null})
  }
  return conditionScopes.get(key)
}
function changed(){conditionEvents.dispatchEvent(new Event('change'))}
globalThis.addEventListener?.('sael:permission-revoked',()=>{conditionScopes.clear();changed()})

// The two analysis views share navigation while keeping their own filters.
export function setupCombinationNavigation(dialog, active, snapshot) {
  const nav=document.createElement('nav')
  nav.setAttribute('aria-label','組合せ検証')
  const entries=[['decision','条件組合せ','decision-preview-open'],
    ['interaction','動作組合せ・時系列','interaction-preview-open']]
  for(const [kind,label,id] of entries){
    const target=document.getElementById(id)
    if(!target||target.hidden)continue
    const button=document.createElement('button')
    button.type='button'
    button.textContent=label
    button.setAttribute('aria-current',kind===active?'page':'false')
    button.disabled=kind===active
    button.onclick=()=>{
      target.dataset.resumeCombination='1'
      dialog.close()
      target.click()
    }
    nav.append(button)
  }
  const sync=document.createElement('label'),toggle=document.createElement('input')
  const summary=document.createElement('span')
  toggle.type='checkbox';summary.setAttribute('aria-live','polite')
  sync.append(toggle,' 条件同期')
  nav.append(sync,summary)
  const state=scopeState(snapshot)
  toggle.disabled=!state
  function display(){
    const current=scopeState(snapshot)
    toggle.checked=!!current?.enabled
    const selection=current?.selection
    summary.textContent=selection
      ?' · '+selection.tableId+' / '+selection.caseId+' · '+
        Object.entries(selection.assignments).map(([axis,value])=>axis+'='+value).join(', ')+
        (active==='interaction'?' · 参照条件（動作条件への対応は未確定）':'')
      :current?.enabled?' · 条件セルを選択してください。':''
  }
  toggle.onchange=()=>{
    const current=scopeState(snapshot)
    if(!current)return
    current.enabled=toggle.checked
    if(!current.enabled)current.selection=null
    changed()
  }
  conditionEvents.addEventListener('change',display)
  display()
  dialog.querySelector('header').after(nav)
  return {
    read(){
      const current=scopeState(snapshot)
      return current?.enabled&&current.selection?structuredClone(current.selection):null
    },
    subscribe(listener){conditionEvents.addEventListener('change',listener)},
    publish(data,row){
      const current=scopeState(snapshot)
      if(!current?.enabled)return
      if(!data||data.projectId!==snapshot.projectId||data.snapshotId!==snapshot.snapshotId||data.profileId!==snapshot.profileId||
        !data.tableId||!data.previewDigest||!row?.id||!row.selections||
        typeof row.selections!=='object'||Array.isArray(row.selections))return
      const entries=Object.entries(row.selections)
      if(!entries.length||entries.length>256||entries.some(([axis,value])=>
        !axis||axis.length>256||typeof value!=='string'||value.length>256))return
      current.selection={tableId:data.tableId,caseId:row.id,previewDigest:data.previewDigest,
        assignments:Object.fromEntries(entries)}
      changed()
    },
    clear(){
      const current=scopeState(snapshot)
      if(current?.selection){current.selection=null;changed()}
    }
  }
}

export function takeCombinationResume(button){
  const resume=button.dataset.resumeCombination==='1'
  delete button.dataset.resumeCombination
  return resume
}
