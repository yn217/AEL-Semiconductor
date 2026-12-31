import {request as fetch} from '../services/connection.mjs'
import {visibleSourcePosition} from '../features/spec-rtl/source-window.mjs'
import {createSourcePinQueue} from '../state/source-pin-queue.mjs'
import {isComparableArtifact} from '../features/spec-rtl/file-search.mjs'
import {applyTablist} from './accessibility.mjs'
import {bindResultListNavigation} from './result-list-navigation.mjs'
import {createOpenMeasurement} from '../rendering/open-measurement.mjs'
const archiveQueue=createSourcePinQueue(2)
export function linkedTabRanges(tab,highlightSource){
  if(tab.highlightSource!==highlightSource&&!tab.pendingJump)tab.jumpAnchor=null
  tab.pendingJump=false
  tab.highlightSource=highlightSource
  return tab.jumpAnchor?[tab.jumpAnchor]:(highlightSource||[]).filter(a=>a.artifact===tab.file.id)
}
// Manual tabs keep immutable artifact identity. Only the follow view may be
// replaced by selection changes. The file picker renders a bounded result page.
export function setupArtifactTabs({files,snapshot,onChange,firstLine,cancel,searchWorker,onPreview,side='right'}) {
  const left=side==='left'
  const openMeasurement=createOpenMeasurement({
    enabled:()=>document.documentElement.hasAttribute('data-render-metrics'),
    now:()=>performance.now(),frame:callback=>requestAnimationFrame(callback),
    emit:(name,detail)=>window.dispatchEvent(new CustomEvent(name,{detail}))
  })
  window.addEventListener('sael:metrics-stopped',()=>openMeasurement.stop())
  const bar=document.getElementById(left?'spec-tabs':'artifact-tabs')
  const dialog=document.createElement('dialog')
  dialog.setAttribute('aria-label',left?'左ペインのファイルを開く':'比較ファイルを開く')
  dialog.innerHTML='<header><strong>'+(left?'左ペインのファイルを開く':'比較ファイルを開く')+'</strong><button type="button" data-close>閉じる</button></header>'+
    '<input type="search" aria-label="ファイル名で検索" placeholder="ファイル名で検索"><div data-results></div>'
  document.body.append(dialog)
  const input=dialog.querySelector('input'), results=dialog.querySelector('[data-results]')
  const hint=document.createElement('small')
  hint.id=(left?'spec':'compare')+'-file-search-hint'
  hint.textContent='↓ で結果へ、先頭で ↑ を押すと検索欄へ戻ります。'
  input.setAttribute('aria-describedby',hint.id)
  input.after(hint)
  bindResultListNavigation(input,results)
  const eligible=files.filter(isComparableArtifact)
  const byId=new Map(eligible.map(file=>[file.id,file]))
  const tabs=new Map()
  const closed=new Map() // Retain view state for the bounded comparison history.
  const storageKey='sael:tabs:'+snapshot.projectId+':'+snapshot.profileId+':'+side
  let active=null, signature='', pickerChoice=null, pickerKinds=null
  const key=f=>JSON.stringify([snapshot.snapshotId,snapshot.profileId,f.id])
  const kind=f=>f.artifactKind==='log'?'log':f.artifactKind==='spec'?'spec':['test','uvm'].includes(f.artifactKind)?'test':
    ['sva','checker','coverage'].includes(f.artifactKind)?'sva':'rtl'
  const paneFor=t=>left?'spec':['rtl','spec','test'].includes(t.kind)?'rtl':'verification'
  function paint(){
    const next=JSON.stringify([active,[...tabs].map(([id,t])=>[id,t.archiveState])])
    if(next===signature)return
    signature=next
    const focusKey=bar.contains(document.activeElement)?document.activeElement?.dataset.focusKey:null
    bar.replaceChildren()
    function button(label,action,selected=false,isTab=false,key=null){
      const b=document.createElement('button')
      b.type='button'
      if(isTab){b.dataset.tabRole='tab';b.setAttribute('aria-selected',String(selected))}
      if(key!==null)b.dataset.focusKey=key
      b.textContent=label;b.classList.toggle('on',selected)
      b.onclick=action;bar.append(b);return b
    }
    button('追従表示',()=>select(null),active===null,true,'follow')
    for(const [id,t] of tabs){
      const archiveLabel={pending:' · 保存中',busy:' · 待機上限',failed:' · 保存失敗'}[t.archiveState]||''
      const b=button('📌 '+t.file.path+(t.old?' · 旧版':'')+archiveLabel,()=>select(id),active===id,true,'tab:'+id)
      b.title=t.file.path+' · '+snapshot.profileId
      const close=button('×',()=>closeTab(id),false,false,'close:'+id)
      close.setAttribute('aria-label',t.file.path+' を閉じる')
    }
    const selected=tabs.get(active), current=selected&&byId.get(selected.file.id)
    if(selected?.old&&current)button('現行版を開く',()=>open(current),false,false,'current')
    if(selected&&['failed','busy'].includes(selected.archiveState))button('旧版保存を再試行',()=>archive(selected),false,false,'retry:'+active)
    button('＋ ファイル',()=>{pickerKinds=null;input.value='';filter();dialog.showModal();input.focus()},false,false,'open')
    applyTablist(bar,left?'左ペインのファイルタブ':'比較ファイルのタブ',document.getElementById(left?'spec':paneFor(tabs.get(active)||{kind:'rtl'})))
    if(focusKey){
      const replacement=[...bar.querySelectorAll('[data-focus-key]')].find(b=>b.dataset.focusKey===focusKey)||
        bar.querySelector('[data-tab-role="tab"][aria-selected="true"]')
      replacement?.focus({preventScroll:true})
    }
  }
  function capture(){
    if(!active)return
    const t=tabs.get(active), pane=document.getElementById(paneFor(t))
    // A maximized opposite pane has no usable geometry. Preserve the last
    // position until this pane is visible again.
    if(pane.dataset.manualTab!==active||pane.dataset.manualReady!=='yes'||!pane.getClientRects().length)return
    const position=visibleSourcePosition(pane,firstLine(paneFor(t))||1)
    if(position){t.line=position.line;t.scroll=position.scroll}
  }
  function select(id,quiet=false){
    if(id===active)return
    capture();active=id;paint();if(!quiet)onChange(id?tabs.get(id):null)
  }
  function closeTab(id){
    if(active===id)select(null)
    if(tabs.has(id)){
      closed.delete(id);closed.set(id,tabs.get(id))
      if(closed.size>128)closed.delete(closed.keys().next().value)
    }
    tabs.delete(id);paint()
  }
  function open(f){
    pickerChoice=f
    const id=key(f)
    if(!tabs.has(id)){
      tabs.set(id,closed.get(id)||{id,file:f,kind:kind(f),scroll:null,line:null})
      closed.delete(id)
    }
    const t=tabs.get(id)
    openMeasurement.start(document.getElementById(paneFor(t)),t.file.id,t.requestedLine||t.line||1,t.file.lines)
    if(!t.archived&&t.archiveState!=='pending')archive(t)
    select(id);dialog.close()
  }
  function archive(t){
    t.archiveState='pending';paint()
    const key=JSON.stringify([snapshot.snapshotId,t.file.id,t.file.hash])
    archiveQueue.run(key,async()=>{
      const response=await fetch('/api/v1/source-pin',{method:'POST',headers:{
        'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
        body:JSON.stringify({snapshotId:snapshot.snapshotId,artifactId:t.file.id,hash:t.file.hash})})
      if(!response.ok)throw Error('pin')
    }).then(()=>{
      t.archived=true;delete t.archiveState
    },error=>{t.archiveState=error?.code==='PIN_QUEUE_FULL'?'busy':'failed'}).then(()=>paint())
  }
  let ticket=0, timer, previewTimer, previewButton
  let interaction=0,pendingPageFocus=null
  for(const type of ['pointerdown','keydown','focusin'])dialog.addEventListener(type,()=>interaction++,{passive:true})
  function cancelPreview(button){
    if(button&&button!==previewButton)return
    clearTimeout(previewTimer);previewButton=null
  }
  function preview(button,file){
    cancelPreview()
    if(!onPreview)return
    previewButton=button
    previewTimer=setTimeout(()=>{
      if(dialog.open&&button.isConnected)onPreview(file)
      previewButton=null
    },120)
  }
  function filter(offset=0,focusDirection=0){
    const current=++ticket
    pendingPageFocus=focusDirection?{ticket:current,interaction,direction:focusDirection}:null
    results.textContent='検索中…'
    searchWorker.postMessage({type:'file-search',side,ticket:current,term:input.value,offset,kinds:pickerKinds})
  }
  searchWorker.addEventListener('message',({data})=>{
    if(data?.type!=='file-search'||data.side!==side||data.ticket!==ticket)return
    results.replaceChildren()
    if(data.error){results.textContent='ファイル索引を取得できません。再検索してください。';return}
    const offset=data.offset||0
    const note=document.createElement('p')
    note.textContent=data.total+' 件 · '+(data.total?offset+1:0)+'–'+Math.min(offset+100,data.total)
    results.append(note)
    for(const id of data.ids){
      const f=byId.get(id)
      if(!f)continue
      const b=document.createElement('button');b.textContent=f.path+' · '+f.artifactKind
      b.addEventListener('pointerenter',event=>{if(event.pointerType!=='touch')preview(b,f)})
      b.addEventListener('pointerleave',()=>cancelPreview(b))
      b.addEventListener('focus',()=>preview(b,f))
      b.addEventListener('blur',()=>cancelPreview(b))
      b.onclick=()=>open(f);results.append(b)
    }
    const nav=document.createElement('nav')
    function pageButton(label,start){
      const b=document.createElement('button');b.type='button';b.textContent=label
      const direction=start<offset?-1:1
      b.dataset.pageDirection=String(direction)
      b.onclick=()=>filter(start,direction);nav.append(b)
    }
    if(offset>0)pageButton('前へ',Math.max(0,offset-100))
    if(offset+100<data.total)pageButton('次へ',offset+100)
    if(nav.childElementCount)results.append(nav)
    if(pendingPageFocus?.ticket===ticket&&pendingPageFocus.interaction===interaction){
      const direction=pendingPageFocus.direction
      const target=nav.querySelector('[data-page-direction="'+direction+'"]')||
        (direction>0?results.querySelector('button'):Array.from(results.querySelectorAll('button')).filter(b=>!b.dataset.pageDirection).at(-1))
      target?.focus()
    }
    pendingPageFocus=null
  })
  function cancelSearch(){
    cancelPreview()
    clearTimeout(timer);ticket++
    searchWorker.postMessage({type:'file-search-cancel',side})
  }
  input.oninput=()=>{cancelSearch();timer=setTimeout(filter,120)}
  dialog.addEventListener('close',cancelSearch)
  dialog.querySelector('[data-close]').onclick=()=>dialog.close()
  paint()
  return {
    get current(){return active?tabs.get(active):null},
    pickFile(kinds=null){
      pickerChoice=null;pickerKinds=kinds;input.value='';filter();dialog.showModal();input.focus()
      return new Promise(resolve=>dialog.addEventListener('close',()=>resolve(pickerChoice),{once:true}))
    },
    openFile(id,line,span=null){
      const file=byId.get(id)
      if(!file)return
      if(Number.isInteger(line)&&line>0){
        const tabId=key(file), tab=tabs.get(tabId)||closed.get(tabId)
        const jumpAnchor=span?{id:'JUMP-'+id,artifact:id,kind:'Anchor',valid:true,snapshot:{span}}:null
        if(tab){tab.line=line;tab.requestedLine=line;tab.scroll=null;tab.jumpAnchor=jumpAnchor;tab.pendingJump=true}
        else closed.set(tabId,{id:tabId,file,kind:kind(file),line,requestedLine:line,scroll:null,jumpAnchor,pendingJump:true})
        if(active===tabId){
          openMeasurement.start(document.getElementById(paneFor(tab)),file.id,line,file.lines)
          this.invalidate();onChange(tabs.get(tabId));return
        }
      }
      open(file)
    },
    follow(){select(null,true)},
    activate(id){
      if(id&&!tabs.has(id)){
        const previous=closed.get(id)
        if(previous){tabs.set(id,previous);closed.delete(id)}
        else{
          let file
          try{file=byId.get(JSON.parse(id)[2])}catch{}
          if(file&&key(file)===id)tabs.set(id,{id,file,kind:kind(file),scroll:null,line:null})
        }
      }
      select(id&&tabs.has(id)?id:null,true)
    },
    restorePosition(position){
      const tab=active?tabs.get(active):null
      if(!tab||tab.file.id!==position?.art||tab.file.hash!==position.hash)return
      tab.line=position.line;tab.scroll=position.scroll
      delete tab.requestedLine
    },
    serialize(){
      capture()
      const saved=[...tabs.values()].map(t=>({id:t.id,file:{
        id:t.file.id,path:t.file.path,hash:t.file.hash,artifactKind:t.file.artifactKind,lines:t.file.lines
      },line:t.line,scroll:t.scroll,old:t.old,archived:t.archived}))
      return {active,tabs:saved,snapshot:snapshot.snapshotId}
    },
    save(){
      try{sessionStorage.setItem(storageKey,JSON.stringify(this.serialize()))}catch{}
    },
    restore(source){
      try{
        const saved=source===undefined?JSON.parse(sessionStorage.getItem(storageKey)||'null'):source
        if(!saved||!Array.isArray(saved.tabs))return null
        for(const entry of saved.tabs.slice(0,200)){
          if(!entry.file?.id||!entry.id)continue
          const current=byId.get(entry.file.id)
          const changed=!current||current.hash!==entry.file.hash||current.artifactKind!==entry.file.artifactKind
          const unavailable=changed&&!entry.archived
          const old=saved.snapshot!==snapshot.snapshotId||entry.old
          const t={...entry,file:changed?entry.file:current,kind:kind(entry.file),old,unavailable,archiveFile:changed&&entry.archived}
          tabs.set(t.id,t)
        }
        active=tabs.has(saved.active)?saved.active:null
        paint()
        return active?tabs.get(active):null
      }catch{return null}
    },
    async mount(load,highlightSource=null){
      const t=active?tabs.get(active):null
      if(!t)return
      const pane=document.getElementById(paneFor(t))
      if(t.unavailable){
        if(pane.dataset.manualTab===t.id&&pane.dataset.manualReady==='unavailable')return
        cancel(paneFor(t))
        pane.dataset.manualTab=t.id;pane.dataset.manualReady='unavailable'
        const note=document.createElement('p')
        note.textContent='旧版の原文は現在の索引にありません。'
        pane.replaceChildren(note)
        const current=byId.get(t.file.id)
        if(current){
          const b=document.createElement('button');b.textContent='現行版を開く'
          b.onclick=()=>open(current)
          pane.append(b)
        }
        return
      }
      if(t.highlightSource===highlightSource&&pane.dataset.manualTab===t.id&&(pane.dataset.manualReady==='loading'||
        pane.dataset.manualReady==='yes'&&pane.querySelector('.row,.raw')))return
      // A one-off source jump must not mask the next selection's linked ranges.
      const ranges=linkedTabRanges(t,highlightSource)
      pane.dataset.manualTab=t.id;delete pane.dataset.manualReady
      pane.dataset.manualReady='loading'
      const requestedLine=t.requestedLine
      await load(paneFor(t),t.file.id,ranges,requestedLine||(ranges.length?undefined:t.line||1),false,null,t.archiveFile?t.file:null)
      if(t.requestedLine===requestedLine)delete t.requestedLine
      if(active!==t.id||pane.dataset.manualTab!==t.id||t.highlightSource!==highlightSource)return
      if(!pane.querySelector('.row,.raw')){delete pane.dataset.manualReady;return}
      pane.dataset.manualFirst=String(firstLine(paneFor(t))||1)
      pane.dataset.manualReady='yes'
      if(t.scroll){
        const row=pane.querySelector('[data-source-line="'+t.line+'"]')
        if(row){pane.scrollTop+=row.getBoundingClientRect().top-pane.getBoundingClientRect().top-t.scroll[1];pane.scrollLeft=t.scroll[0]}
      }
    },
    invalidate(){
      for(const id of left?['spec']:['rtl','verification']){
        const pane=document.getElementById(id)
        delete pane.dataset.manualTab;delete pane.dataset.manualReady
      }
    }
  }
}
