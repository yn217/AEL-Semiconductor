// Store only the same identifiers and coordinates already present in the URL.
const keys=new Set(['project','profile','req','rev','follow','preview','pin','swapped','pane','raw','layout',
  'leftPattern','sva','right','pattern','checkpoint','gap','file','sl','sc','el','ec','anchor','format','three'])

export function resumeQuery(value,project,profile,revision){
  if(typeof value!=='string'||value.length>2048)return null
  const query=new URLSearchParams(value.replace(/^#/,''))
  if([...query.keys()].some(k=>!keys.has(k))||query.get('project')!==project||
    query.get('profile')!==profile||query.get('rev')!==revision||
    !/^[A-Z][A-Z0-9_-]*$/.test(query.get('req')||''))return null
  if(new Set(query.keys()).size!==[...query.keys()].length)return null
  for(const [key,value] of query){
    if(['req','pin','pattern','checkpoint','gap','file','anchor'].includes(key)&&
      !/^[A-Za-z][A-Za-z0-9_-]{0,159}$/.test(value))return null
    if(['sl','sc','el','ec'].includes(key)&&!/^[1-9][0-9]{0,7}$/.test(value))return null
    if(['follow','preview','swapped','raw','leftPattern','sva','three'].includes(key)&&value!=='1')return null
    if(key==='right'&&!['rtl','spec','pattern','sva','test','evidence','log'].includes(value))return null
    if(key==='layout'&&value!=='stacked')return null
    if(key==='pane'&&!['spec','right'].includes(value))return null
    if(key==='format'&&value!=='source')return null
  }
  return '#'+query.toString()
}

export function guideAction(kind,ready,pattern,checkpoint){
  if(kind==='rtl')return ready?['pattern','検証パタンを確認']:['rtl','関連 RTL を確認']
  if(kind==='pattern')return pattern&&checkpoint?['evidence','選択中の実行証跡を確認']:
    ['checkpoint','チェックポイントを選ぶ']
  if(kind==='evidence')return ['pattern','検証パタンに戻る']
  return ['pattern','検証パタンへ']
}

export function resumePanes(value){
  const panes={}
  for(const id of ['spec','rtl','verification']){
    const p=value?.[id]
    if(!p||!Number.isFinite(p.x)||!Number.isFinite(p.y)||p.x<0||p.y<0||p.x>1e9||p.y>1e9)continue
    if(id==='verification'&&!p.art){panes[id]={x:p.x,y:p.y};continue}
    if(!/^[A-Z][A-Z0-9_-]*$/.test(p.art||'')||!/^[a-f0-9]{64}$/i.test(p.hash||'')||
      !Number.isSafeInteger(p.line)||p.line<1||p.line>1e9||!Number.isFinite(p.offset)||Math.abs(p.offset)>1e5)continue
    panes[id]={art:p.art,hash:p.hash,line:p.line,offset:p.offset,x:p.x,y:p.y}
  }
  return panes
}

// Keep the active view in tab-local storage. The shared value is an explicit
// resume offer only; another tab's scroll must never replace this tab's view.
export function workSession(raw,context){
  let entry
  try{entry=typeof raw==='string'?JSON.parse(raw):raw}catch{entry={query:raw}}
  if(!entry||typeof entry!=='object'||(entry.schemaVersion!=null&&entry.schemaVersion!==1))return null
  const query=resumeQuery(entry.query,context.project,context.profile,context.revision)
  if(!query)return null
  return {schemaVersion:1,sessionId:typeof entry.sessionId==='string'?entry.sessionId:null,
    query,panes:resumePanes(entry.panes)}
}

export function createWorkSessionStorage(shared,tab,key,context,sessionId){
  let lastQuery=null
  function read(storage,storageKey){try{return workSession(storage.getItem(storageKey),context)}catch{return null}}
  return {
    latest(){return read(shared,key)},
    current(){return read(tab,key+'.tab')},
    write(query,panes){
      const safe=resumeQuery(query,context.project,context.profile,context.revision)
      if(!safe)return false
      const entry={schemaVersion:1,sessionId,query:safe,panes:resumePanes(panes)}
      const raw=JSON.stringify(entry)
      try{tab.setItem(key+'.tab',raw)}catch{}
      const previous=read(shared,key)
      // Only a selection change takes ownership of the shared resume offer.
      // Background scrolling from an older tab cannot displace a newer tab.
      if(safe!==lastQuery||previous?.sessionId===sessionId){
        try{shared.setItem(key,raw)}catch{return false}
      }
      lastQuery=safe
      return true
    }
  }
}

export function setupWorkGuide(context,actions){
  const root=document.getElementById('work-guide')
  const status=root.querySelector('[data-context]'), next=root.querySelector('[data-next]')
  const resume=root.querySelector('[data-resume]'), pick=root.querySelector('[data-pick]')
  const key=['sael.last-work',context.project,context.profile].map(encodeURIComponent).join(':')
  const sessionId=globalThis.crypto?.randomUUID?.()||`${Date.now()}-${Math.random()}`
  const storage=name=>({getItem:k=>globalThis[name].getItem(k),setItem:(k,v)=>globalThis[name].setItem(k,v)})
  const sessions=createWorkSessionStorage(storage('localStorage'),storage('sessionStorage'),key,context,sessionId)
  let started=false, leaving=false, saved=null, savedPanes={}, pending={}, lastQuery=null, timer=0
  try{
    const entry=sessions.latest(), current=sessions.current()
    saved=entry?.query||null
    savedPanes=entry?.panes||{}
    if(current?.query===location.hash)pending=current.panes
    const pendingRaw=sessionStorage.getItem(key+'.resume')
    sessionStorage.removeItem(key+'.resume')
    const entryPending=JSON.parse(pendingRaw||'null')
    if(entryPending&&entryPending.query===location.hash&&
      resumeQuery(entryPending.query,context.project,context.profile,context.revision))pending=resumePanes(entryPending.panes)
  }catch{}
  const deepLink=new URLSearchParams(location.hash.slice(1)).has('req')
  if(deepLink)started=true
  resume.hidden=!saved||deepLink
  globalThis.addEventListener?.('storage',event=>{
    if(event.key!==key||deepLink||started)return
    const entry=sessions.latest()
    saved=entry?.query||null;savedPanes=entry?.panes||{}
    resume.hidden=!saved
  })
  resume.onclick=()=>{if(saved){
    try{sessionStorage.setItem(key+'.resume',JSON.stringify({query:saved,panes:savedPanes}))}catch{}
    leaving=true
    history.replaceState(null,'',saved);location.reload()
  }}
  pick.onclick=()=>{actions.pick();started=true}
  next.onclick=()=>{started=true;actions.next()}
  return {
    start(){started=true},
    leaving(){return leaving},
    discard(){pending={}},
    save(query){
      if(!started)return
      const safe=resumeQuery(query,context.project,context.profile,context.revision)
      if(safe){lastQuery=safe;this.capture()}
    },
    capture(){
      if(!started||!lastQuery)return
      clearTimeout(timer)
      timer=setTimeout(()=>{
        try{sessions.write(lastQuery,{...actions.positions(),...pending})}catch{}
      },200)
    },
    flush(){
      clearTimeout(timer)
      if(started&&lastQuery)try{sessions.write(lastQuery,{...actions.positions(),...pending})}catch{}
    },
    peek(id,art,hash){
      const pane=pending[id]
      if(!pane||(art?(pane.art!==art||pane.hash!==hash):!!pane.art))return null
      return pane
    },
    take(id,art,hash){
      const pane=this.peek(id,art,hash)
      if(!pane)return null
      delete pending[id]
      return pane
    },
    update(id,kind,pattern,checkpoint,ready,candidate=false){
      status.textContent=id?`選択中 · ${id}`:'要求を選択してください'
      next.disabled=!id
      next.textContent=kind==='rtl'&&!ready&&candidate?'RTL候補を表示':
        guideAction(kind,ready,pattern,checkpoint)[1]
    }
  }
}

export function workModeFor(kind){
  if(kind==='rtl'||kind==='spec')return 'rtl'
  if(kind==='evidence'||kind==='log')return 'evidence'
  return 'pattern'
}

// Tabs use the existing comparison pane; its current artifact is the
// source of truth, including direct links and changes from other controls.
export function setupWorkModes(container,panel,open){
  const tabs=[...container.querySelectorAll('[role="tab"]')]
  for(const [index,tab] of tabs.entries()){
    tab.addEventListener('click',()=>{
      if(tab.getAttribute('aria-selected')!=='true')open(tab.dataset.workMode)
    })
    tab.addEventListener('keydown',event=>{
      const count=tabs.length
      let next
      if(event.key==='ArrowLeft')next=(index+count-1)%count
      else if(event.key==='ArrowRight')next=(index+1)%count
      else if(event.key==='Home')next=0
      else if(event.key==='End')next=count-1
      else return
      event.preventDefault()
      tabs[next].focus()
    })
  }
  return {
    update(kind){
      const mode=workModeFor(kind)
      const selected=tabs.find(tab=>tab.dataset.workMode===mode)
      for(const tab of tabs){
        tab.setAttribute('aria-selected',String(tab===selected))
        tab.tabIndex=tab===selected?0:-1
      }
      panel.setAttribute('aria-labelledby',selected.id)
      container.querySelector('.mode-context').textContent=mode==='rtl'?'仕様とRTLを比較':
        mode==='evidence'?'要求と検証実行の証跡を確認':'同じ要求の検証パタンと根拠を確認'
    }
  }
}
