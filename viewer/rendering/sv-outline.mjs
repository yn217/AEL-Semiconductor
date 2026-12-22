import {visibleSourcePosition} from '../features/spec-rtl/source-window.mjs'

export async function precedingOutlineUnit(readPage,line,size=50){
  const first=await readPage(0)
  let lo=0,hi=Math.ceil(first.total/size),best=first
  while(lo<hi){
    const mid=Math.floor((lo+hi)/2), data=await readPage(mid*size)
    if(data.items.length&&data.items[0].line<=line){best=data;lo=mid+1}else hi=mid
  }
  return best.items.findLast(item=>item.line<=line)||null
}

export function setupSvOutline(button,{getView,jump,request,session}){
  const dialog=document.createElement('dialog')
  dialog.setAttribute('aria-label','RTL 設計単位')
  dialog.innerHTML='<header><strong>RTL 設計単位</strong><button data-close>閉じる</button></header>'+
    '<button data-track aria-pressed="false">現在位置の設計単位を追跡</button>'+
    '<p role="status"></p><div data-units></div><nav><button data-prev>前へ</button><button data-next>次へ</button></nav>'
  document.body.append(dialog)
  const status=dialog.querySelector('[role=status]'), list=dialog.querySelector('[data-units]')
  const prev=dialog.querySelector('[data-prev]'), next=dialog.querySelector('[data-next]')
  let controller=null, owner=null, offset=0
  const size=50
  const current=()=>{const view=getView();return view&&owner&&view.art===owner.art&&view.hash===owner.hash}
  async function page(start){
    controller?.abort()
    const active=controller=new AbortController()
    offset=start
    list.replaceChildren()
    prev.disabled=next.disabled=true
    status.textContent='設計単位を読み込み中…'
    try{
      const query=new URLSearchParams({artifact:owner.art,hash:owner.hash,start:String(start),size:String(size)})
      const response=await request('/api/v1/sv-outline?'+query,{
        signal:active.signal,headers:{'X-SAEL-Session':session()||''}})
      if(!response.ok)throw Error('設計単位を取得できません。表示版を確認してください。')
      const data=await response.json()
      if(active.signal.aborted)return
      if(!current())throw Error('表示ファイルが変わりました。閉じて開き直してください。')
      status.textContent=data.total ? (start+1)+'–'+Math.min(start+size,data.total)+' / '+data.total : '設計単位なし'
      for(const unit of data.items){
        const item=document.createElement('button')
        item.textContent=unit.name+' · L'+unit.line+':'+unit.column
        item.onclick=()=>{
          if(!current()){status.textContent='表示ファイルが変わりました。';return}
          dialog.close()
          jump(unit.line)
        }
        list.append(item)
      }
      prev.disabled=start===0
      next.disabled=start+size>=data.total
    }catch(error){if(!active.signal.aborted)status.textContent=error.message}
  }
  button.onclick=()=>{
    owner=getView()
    if(!owner)return
    dialog.showModal()
    page(0)
  }
  dialog.querySelector('[data-close]').onclick=()=>dialog.close()
  dialog.addEventListener('close',()=>{controller?.abort();owner=null})
  prev.onclick=()=>page(Math.max(0,offset-size))
  next.onclick=()=>page(offset+size)

  // Tracking is opt-in because building the design-unit index can read a
  // large source file. Subsequent lookups use bounded, cached outline pages.
  const pane=document.getElementById('rtl'), crumb=document.createElement('nav')
  crumb.className='sv-breadcrumb';crumb.setAttribute('aria-label','RTL の現在位置')
  crumb.hidden=true;pane.before(crumb)
  let tracking=false, lookup=null, timer=0, lastKey=''
  const pages=new Map()
  function remember(key,value){
    pages.delete(key);pages.set(key,value)
    while(pages.size>32)pages.delete(pages.keys().next().value)
    return value
  }
  async function read(view,path,params,signal){
    const query=new URLSearchParams({artifact:view.art,hash:view.hash,...params})
    const response=await request(path+'?'+query,{signal,headers:{'X-SAEL-Session':session()||''}})
    if(!response.ok)throw Error('設計単位を取得できません。')
    return response.json()
  }
  async function locate(view,line,signal){
    const prefix=view.art+'/'+view.hash+'/'
    async function outline(start){
      const key=prefix+'page/'+start
      return pages.get(key)||remember(key,await read(view,'/api/v1/sv-outline',{start,size},signal))
    }
    const unit=await precedingOutlineUnit(outline,line,size)
    if(!unit)return null
    const key=prefix+'boundary/'+unit.line
    const bounds=pages.get(key)||remember(key,await read(view,'/api/v1/sv-fold-window',
      {first:unit.line,last:unit.line},signal))
    return bounds.items.find(item=>item.line===unit.line&&item.column===unit.column&&
      item.name===unit.name&&line<=item.endLine)||null
  }
  function refresh(){
    lookup?.abort()
    clearTimeout(timer)
    const view=getView()
    if(!tracking||!view||!pane.getClientRects().length){crumb.hidden=true;lastKey='';return}
    crumb.hidden=false
    timer=setTimeout(async()=>{
      const position=visibleSourcePosition(pane,view.first)
      if(!position)return
      const key=view.art+'/'+view.hash+'/'+position.line
      if(key===lastKey)return
      const active=lookup=new AbortController()
      crumb.textContent=view.file.path+' · L'+position.line+' · 読み込み中…'
      try{
        const unit=await locate(view,position.line,active.signal)
        const current=getView()
        if(active.signal.aborted||!current||current.art!==view.art||current.hash!==view.hash)return
        lastKey=key
        crumb.replaceChildren()
        const file=document.createElement('span');file.textContent=view.file.path+' · L'+position.line
        crumb.append(file)
        if(unit){
          const link=document.createElement('button');link.textContent='設計単位 '+unit.name+' · L'+unit.line
          link.onclick=()=>jump(unit.line);crumb.append(link)
        }else{
          const none=document.createElement('span');none.textContent='設計単位の範囲外';crumb.append(none)
        }
        const stop=document.createElement('button');stop.textContent='追跡を停止'
        stop.onclick=()=>{setTracking(false);refresh()};crumb.append(stop)
      }catch(error){
        if(!active.signal.aborted)crumb.textContent=view.file.path+' · '+error.message
      }
    },180)
  }
  const track=dialog.querySelector('[data-track]')
  function setTracking(value){
    tracking=value
    track.textContent=tracking?'現在位置の追跡を停止':'現在位置の設計単位を追跡'
    track.setAttribute('aria-pressed',String(tracking))
  }
  track.onclick=()=>{setTracking(!tracking);dialog.close();refresh()}
  pane.addEventListener('scroll',refresh,{passive:true})
  window.addEventListener('sael:rtl-view',refresh)
}
