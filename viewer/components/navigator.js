import {setStatus} from './accessibility.mjs'
import {navigatorDefault,navigatorWidth} from '../state/workspace-layout.mjs'
import {navigatorKeyAction,navigatorFocusIndex} from './navigator-keyboard.mjs'
import {distinctLabels} from './distinct-labels.mjs'
export function setupWorkNavigator(worker,project,profile,getCurrent,openItem){
  const panel=document.getElementById('work-navigator'), toggle=document.getElementById('navigator-toggle')
  const storage='sael.navigator.'+project+'.'+profile
  let bookmarks=[]
  try{bookmarks=JSON.parse(localStorage.getItem(storage+'.bookmarks')||'[]').filter(x=>typeof x==='string')}catch{}
  const defaultState=navigatorDefault(innerWidth)
  let open=defaultState==='unknown'?innerWidth>=1600:defaultState==='open'
  try{const saved=localStorage.getItem(storage+'.open');if(saved!==null)open=saved==='1'}catch{}
  if(innerWidth<1280)open=false
  let tab='spec', selected=null, ticket=0, timer=0, result=null, pendingFocus=null, pendingIndex=0, pendingEdge=0
  const states=new Map()
  function state(){
    if(!states.has(tab))states.set(tab,{term:'',start:0,collapsed:new Set()})
    return states.get(tab)
  }
  panel.innerHTML='<header><strong>ナビゲータ</strong><button data-close aria-label="ナビを閉じる">×</button></header>'+
    '<details class="navigator-size"><summary>幅</summary><label>ナビの幅 <input type="range" min="180" max="360" step="1" value="240" aria-label="ナビの幅"></label></details>'+
    '<div class="navigator-tabs" role="group" aria-label="ナビの種類"></div>'+
    '<input type="search" aria-label="ナビを絞り込む" placeholder="ID・名前・パスで検索">'+
    '<small>↑↓ 移動 · ←→ 展開 · Enter 開く · B ブックマーク</small>'+
    '<p role="status"></p><div class="navigator-list"></div>'+
    '<footer><button data-prev>‹</button><span></span><button data-next>›</button></footer>'
  const tabs=panel.querySelector('.navigator-tabs'), input=panel.querySelector('input[type=search]')
  const size=panel.querySelector('input[type=range]')
  let width=240
  function setWidth(value,persist=false){
    width=navigatorWidth(value,false)
    size.value=String(width)
    panel.style.setProperty('--navigator-width',width+'px')
    if(persist)window.dispatchEvent(new Event('sael:workspace-navigation-changed'))
  }
  size.oninput=()=>setWidth(Number(size.value))
  size.onchange=()=>setWidth(Number(size.value),true)
  setWidth(width)
  const list=panel.querySelector('.navigator-list'), status=panel.querySelector('[role=status]')
  const prev=panel.querySelector('[data-prev]'), next=panel.querySelector('[data-next]')
  const labels={spec:'仕様',hierarchy:'階層',files:'ファイル',verification:'検証',bookmarks:'★'}
  for(const [key,label] of Object.entries(labels)){
    const button=document.createElement('button')
    button.textContent=label;button.dataset.tab=key
    button.onclick=()=>{tab=key;input.value=state().term;refresh()}
    tabs.append(button)
  }
  function save(){
    try{localStorage.setItem(storage+'.bookmarks',JSON.stringify(bookmarks))}catch{}
  }
  function refresh(reveal=null){
    if(!open)return
    const focused=document.activeElement?.closest?.('[data-navigator-id]')
    if(focused&&list.contains(focused)){
      pendingFocus=focused.dataset.navigatorId;pendingIndex=Number(focused.dataset.navigatorIndex)
    }
    else if(document.activeElement!==document.body)pendingFocus=null
    const s=state(), request=++ticket
    for(const button of tabs.children)button.setAttribute('aria-pressed',String(button.dataset.tab===tab))
    list.replaceChildren();status.textContent='読み込み中…';prev.disabled=next.disabled=true
    worker.postMessage({type:'navigator-page',ticket:request,tab,term:s.term,start:s.start,
      collapsed:[...s.collapsed],bookmarks,reveal:typeof reveal==='string'?reveal:null})
  }
  worker.addEventListener('message',({data})=>{
    if(data?.type!=='navigator-page'||data.ticket!==ticket||!open)return
    if(data.error){status.textContent='ナビゲータを読み込めません。開き直して再試行してください。';return}
    result=data
    const s=state()
    s.start=data.start
    for(const id of data.expanded||[])s.collapsed.delete(id)
    setStatus(status,data.total+' 件')
    panel.querySelector('footer span').textContent=data.total?
      (s.start+1)+'–'+Math.min(s.start+60,data.total):'0'
    prev.disabled=s.start===0;next.disabled=s.start+60>=data.total
    const fragment=document.createDocumentFragment()
    const tree=tab!=='bookmarks'&&!s.term
    const ids=distinctLabels(data.items.map(row=>row.id))
    const descriptions=distinctLabels(data.items.map(row=>row.path||row.title||row.id))
    for(const [index,row] of data.items.entries()){
      const line=document.createElement('div');line.className='navigator-row'
      line.dataset.navigatorId=row.id;line.dataset.navigatorIndex=String(index)
      line.tabIndex=index===0?0:-1
      line.setAttribute('role',tree?'treeitem':'listitem')
      line.setAttribute('aria-label',[row.id,row.path||row.title].filter(Boolean).join(' · '))
      if(tree)line.setAttribute('aria-level',String(Math.min(row.depth||0,8)+1))
      line.setAttribute('aria-selected',String(row.id===selected||row.id===getCurrent()?.id))
      if(row.hasChildren&&tab!=='bookmarks'&&!s.term)line.setAttribute('aria-expanded',String(!s.collapsed.has(row.id)))
      line.style.setProperty('--depth',Math.min(row.depth||0,8))
      if(row.hasChildren&&tab!=='bookmarks'&&!s.term){
        const expand=document.createElement('button')
        expand.tabIndex=-1;expand.dataset.navAction='toggle'
        expand.textContent=s.collapsed.has(row.id)?'▸':'▾'
        expand.setAttribute('aria-label',row.id+' の展開切替')
        expand.setAttribute('aria-expanded',String(!s.collapsed.has(row.id)))
        expand.onclick=()=>{if(s.collapsed.has(row.id))s.collapsed.delete(row.id);else s.collapsed.add(row.id);refresh()}
        line.append(expand)
      }
      const item=document.createElement('button')
      item.tabIndex=-1;item.dataset.navAction='open'
      item.className='navigator-item'
      const identity=document.createElement('span'), description=document.createElement('span')
      const fullDescription=row.path||row.title||row.id
      identity.className='navigator-id';identity.textContent=ids.get(row.id)
      description.className='navigator-description';description.textContent=descriptions.get(fullDescription)
      item.append(identity,description)
      if(identity.textContent!==row.id||description.textContent!==fullDescription){
        const full=document.createElement('span');full.className='navigator-full'
        full.textContent=row.id+' · '+fullDescription;item.append(full)
      }
      item.title=[row.id,row.path||row.title].filter(Boolean).join(' · ')
      if(row.id===selected||row.id===getCurrent()?.id)item.setAttribute('aria-current','true')
      item.onclick=()=>{selected=row.id;openItem(row.id);refresh(tab==='spec'?row.id:null)}
      const star=document.createElement('button'), marked=bookmarks.includes(row.id)
      star.tabIndex=-1;star.dataset.navAction='bookmark'
      star.textContent=marked?'★':'☆';star.setAttribute('aria-label',row.id+' ブックマーク')
      star.setAttribute('aria-pressed',String(marked))
      star.onclick=()=>{
        bookmarks=marked?bookmarks.filter(id=>id!==row.id):[...bookmarks,row.id]
        save();if(tab==='bookmarks'&&state().start>=bookmarks.length)
          state().start=Math.max(0,Math.floor((bookmarks.length-1)/60)*60)
        refresh()
      }
      line.append(item,star);fragment.append(line)
    }
    list.replaceChildren(fragment);list.scrollTop=0
    list.setAttribute('role',tree?'tree':'list');list.setAttribute('aria-label','ナビゲータの項目')
    if((pendingFocus||pendingEdge)&&document.activeElement===document.body){
      const index=navigatorFocusIndex([...list.children].map(line=>line.dataset.navigatorId),pendingFocus,pendingIndex,pendingEdge)
      const target=list.children[index]
      if(target){list.firstElementChild.tabIndex=-1;target.tabIndex=0;target.focus()}
    }
    pendingFocus=null;pendingEdge=0
  })
  // A user action outside the navigator takes priority over a pending refresh.
  for(const type of ['pointerdown','keydown','focusin'])document.addEventListener(type,event=>{
    if(!list.contains(event.target)){pendingFocus=null;pendingEdge=0}
  },true)
  list.addEventListener('focusin',event=>{
    const line=event.target.closest('[data-navigator-id]')
    if(!line)return
    for(const row of list.children)row.tabIndex=row===line?0:-1
  })
  list.addEventListener('keydown',event=>{
    if(event.defaultPrevented||event.isComposing||event.keyCode===229||event.ctrlKey||event.metaKey||event.altKey||event.shiftKey)return
    const line=event.target.closest('[data-navigator-id]')
    if(!line||event.target!==line||!result)return
    const index=Number(line.dataset.navigatorIndex), row=result.items[index], first=list.firstElementChild
    const rowHeight=first?.getBoundingClientRect().height||24
    const action=navigatorKeyAction(event.key,index,result.items,{tree:tab!=='bookmarks'&&!state().term,
      expanded:!state().collapsed.has(row.id),hasChildren:row.hasChildren,pageRows:list.clientHeight/rowHeight,
      hasPrevious:!prev.disabled,hasNext:!next.disabled})
    if(!action)return
    event.preventDefault()
    if(action.action==='page'){
      pendingEdge=action.direction
      state().start=Math.max(0,state().start+action.direction*60)
      refresh()
    }
    else if(action.action==='focus')list.children[action.index]?.focus()
    else line.querySelector('[data-nav-action="'+action.action+'"]')?.click()
  })
  function setOpen(value,persist=true){
    open=value;panel.hidden=!value;toggle.setAttribute('aria-expanded',String(value))
    if(persist)try{localStorage.setItem(storage+'.open',value?'1':'0')}catch{}
    if(value)refresh(tab==='spec'?getCurrent()?.id:null)
    else ticket++
  }
  // Desktop zoom can move an open sidebar into the floating layout.
  // Close it on entry so it cannot cover the comparison after resizing.
  const floating=matchMedia('(max-width: 1279px)')
  let desktopOpen=open
  floating.addEventListener('change',()=>{
    if(floating.matches){desktopOpen=open;setOpen(false,false)}
    else setOpen(desktopOpen,false)
  })
  function userOpen(value){
    setOpen(value,!floating.matches)
    if(!floating.matches)desktopOpen=open
    window.dispatchEvent(new Event('sael:workspace-navigation-changed'))
  }
  toggle.onclick=()=>userOpen(!open)
  panel.querySelector('[data-close]').onclick=()=>userOpen(false)
  input.oninput=()=>{
    state().term=input.value;state().start=0;ticket++
    clearTimeout(timer);timer=setTimeout(refresh,80)
  }
  prev.onclick=()=>{state().start=Math.max(0,state().start-60);refresh()}
  next.onclick=()=>{if(result){state().start+=60;refresh()}}
  setOpen(open,false)
  return {select:id=>{selected=id;if(open&&tab==='spec')refresh(id)},
    getWidth:()=>width,restoreWidth:value=>setWidth(value),
    restoreOpen:value=>{if(typeof value==='boolean'){setOpen(value,false);desktopOpen=open}}}
}
