import {setStatus} from './accessibility.mjs'
import {navigatorDefault} from '../state/workspace-layout.mjs'
export function setupWorkNavigator(worker,project,profile,getCurrent,openItem){
  const panel=document.getElementById('work-navigator'), toggle=document.getElementById('navigator-toggle')
  const storage='sael.navigator.'+project+'.'+profile
  let bookmarks=[]
  try{bookmarks=JSON.parse(localStorage.getItem(storage+'.bookmarks')||'[]').filter(x=>typeof x==='string')}catch{}
  const defaultState=navigatorDefault(innerWidth)
  let open=defaultState==='unknown'?innerWidth>=1600:defaultState==='open'
  try{const saved=localStorage.getItem(storage+'.open');if(saved!==null)open=saved==='1'}catch{}
  if(innerWidth<1280)open=false
  let tab='spec', selected=null, ticket=0, timer=0, result=null
  const states=new Map()
  function state(){
    if(!states.has(tab))states.set(tab,{term:'',start:0,collapsed:new Set()})
    return states.get(tab)
  }
  panel.innerHTML='<header><strong>ナビゲータ</strong><button data-close aria-label="ナビを閉じる">×</button></header>'+
    '<div class="navigator-tabs" role="group" aria-label="ナビの種類"></div>'+
    '<input type="search" aria-label="ナビを絞り込む" placeholder="ID・名前・パスで検索">'+
    '<p role="status"></p><div class="navigator-list"></div>'+
    '<footer><button data-prev>‹</button><span></span><button data-next>›</button></footer>'
  const tabs=panel.querySelector('.navigator-tabs'), input=panel.querySelector('input')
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
    for(const row of data.items){
      const line=document.createElement('div');line.className='navigator-row'
      line.setAttribute('role','treeitem');line.setAttribute('aria-level',String(Math.min(row.depth||0,8)+1))
      line.setAttribute('aria-selected',String(row.id===selected||row.id===getCurrent()?.id))
      if(row.hasChildren&&tab!=='bookmarks'&&!s.term)line.setAttribute('aria-expanded',String(!s.collapsed.has(row.id)))
      line.style.setProperty('--depth',Math.min(row.depth||0,8))
      if(row.hasChildren&&tab!=='bookmarks'&&!s.term){
        const expand=document.createElement('button')
        expand.textContent=s.collapsed.has(row.id)?'▸':'▾'
        expand.setAttribute('aria-label',row.id+' の展開切替')
        expand.setAttribute('aria-expanded',String(!s.collapsed.has(row.id)))
        expand.onclick=()=>{if(s.collapsed.has(row.id))s.collapsed.delete(row.id);else s.collapsed.add(row.id);s.start=0;refresh()}
        line.append(expand)
      }
      const item=document.createElement('button')
      item.className='navigator-item';item.textContent=row.path||row.id+' · '+row.title
      item.title=item.textContent
      if(row.id===selected||row.id===getCurrent()?.id)item.setAttribute('aria-current','true')
      item.onclick=()=>{selected=row.id;openItem(row.id);refresh(tab==='spec'?row.id:null)}
      const star=document.createElement('button'), marked=bookmarks.includes(row.id)
      star.textContent=marked?'★':'☆';star.setAttribute('aria-label',row.id+' ブックマーク')
      star.setAttribute('aria-pressed',String(marked))
      star.onclick=()=>{
        bookmarks=marked?bookmarks.filter(id=>id!==row.id):[...bookmarks,row.id]
        save();if(tab==='bookmarks'&&state().start>=bookmarks.length)state().start=0
        refresh()
      }
      line.append(item,star);fragment.append(line)
    }
    list.replaceChildren(fragment);list.scrollTop=0
    list.setAttribute('role',tab==='bookmarks'||s.term?'list':'tree');list.setAttribute('aria-label','ナビゲータの項目')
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
  toggle.onclick=()=>{setOpen(!open,!floating.matches);if(!floating.matches)desktopOpen=open}
  panel.querySelector('[data-close]').onclick=()=>{setOpen(false,!floating.matches);if(!floating.matches)desktopOpen=open}
  input.oninput=()=>{
    state().term=input.value;state().start=0;ticket++
    clearTimeout(timer);timer=setTimeout(refresh,80)
  }
  prev.onclick=()=>{state().start=Math.max(0,state().start-60);refresh()}
  next.onclick=()=>{if(result){state().start+=60;refresh()}}
  setOpen(open,false)
  return {select:id=>{selected=id;if(open&&tab==='spec')refresh(id)}}
}
