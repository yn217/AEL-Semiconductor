import {request as fetch} from '../../services/connection.mjs'
import {catalogWindow,catalogRowDestination,catalogFocusTarget,CATALOG_ROW_HEIGHT as HEIGHT,CATALOG_PAGE_SIZE as PAGE} from '../../services/catalog-window.mjs'

export function setupPatternCatalog(button,{snapshot,owner,select}){
  const dialog=document.createElement('dialog')
  dialog.className='pattern-catalog-dialog'
  dialog.setAttribute('aria-label','検証パタン一覧')
  dialog.innerHTML='<header><strong>検証パタン一覧</strong><button type="button" data-close>閉じる</button></header>'+
    '<form><label>検索 <input name="q" maxlength="128" placeholder="ID・タイトル・手法・観点"></label>'+
    '<label><input type="checkbox" data-all> 全Profile</label><button>検索</button></form>'+
    '<p role="status"></p><div class="pattern-catalog-scroll" tabindex="0" aria-label="パタン一覧のスクロール領域">'+
    '<table><thead><tr></tr></thead><tbody></tbody></table></div>'+
    '<nav><button data-prev>前の50件</button><button data-next>次の50件</button></nav>'
  document.body.append(dialog)
  const status=dialog.querySelector('[role=status]'), body=dialog.querySelector('tbody')
  const head=dialog.querySelector('thead tr'), input=dialog.querySelector('input')
  const scroller=dialog.querySelector('.pattern-catalog-scroll')
  const prev=dialog.querySelector('[data-prev]'), next=dialog.querySelector('[data-next]')
  let requirement=null,query='',sort='id',desc=false,total=0,generation=0,controller=null
  let pages=new Map(),pending=new Map(),errors=new Set(),mountedRows=new Map(),frame=0,renderKey='',activeRequests=0,focusIndex=null
  let viewportHeight=400,headerHeight=32
  const columns=[['id','ID',160],['title','タイトル',200],['method','手法',110],['viewpoints','観点',120],
    ['profiles','Profile',120],['preconditions','前提（先頭2件）',180],['stimulus','刺激（先頭2件）',180],
    ['expected','期待結果',250],['verification','実装・実行証跡',220],['lifecycle','状態',100]]
  const widths=new Map()
  function headers(){
    head.replaceChildren()
    for(const [key,label,width] of columns){
      const th=document.createElement('th');th.style.width=(widths.get(key)||width)+'px';th.scope='col'
      const title=document.createElement('button')
      if(key==='verification')title.title='要確認の証跡から並べ替え'
      title.textContent=label+(sort===key?(desc?' ↓':' ↑'):'')
      if(title.tagName==='BUTTON'){
        title.type='button';title.onclick=()=>{desc=sort===key?!desc:false;sort=key;headers();reset()}
        th.setAttribute('aria-sort',sort===key?(desc?'descending':'ascending'):'none')
      }
      const handle=document.createElement('span');handle.className='catalog-resize';handle.tabIndex=0
      handle.setAttribute('role','separator');handle.setAttribute('aria-label',label+' 列幅')
      handle.setAttribute('aria-orientation','vertical')
      const setWidth=width=>{const value=Math.max(70,width);widths.set(key,value);th.style.width=value+'px'}
      handle.onkeydown=e=>{if(e.key==='ArrowLeft'||e.key==='ArrowRight'){
        e.preventDefault();setWidth(th.getBoundingClientRect().width+(e.key==='ArrowRight'?16:-16))
      }}
      handle.onpointerdown=e=>{e.preventDefault();handle.setPointerCapture(e.pointerId)
        const x=e.clientX,w=th.getBoundingClientRect().width
        handle.onpointermove=ev=>{setWidth(w+ev.clientX-x)}
        handle.onlostpointercapture=()=>{handle.onpointermove=null}
      }
      th.append(title,handle);head.append(th)
    }
  }
  function schedule(){if(!frame)frame=requestAnimationFrame(()=>{frame=0;render()})}
  function cancelPending(){
    for(const request of pending.values())request.abort()
    pending.clear()
  }
  function reset(){
    controller?.abort();cancelPending();controller=new AbortController();generation++
    pages=new Map();pending=new Map();errors=new Set();mountedRows=new Map();total=0;renderKey='';focusIndex=null
    body.replaceChildren();scroller.scrollTop=0
    load(0)
  }
  async function load(offset){
    if(pending.has(offset)||pages.has(offset)||errors.has(offset)||activeRequests>=3)return
    const ticket=generation, request=new AbortController(), signal=request.signal
    pending.set(offset,request);activeRequests++
    try{
      const params=new URLSearchParams({q:query,sort,desc:desc?'1':'0',start:String(offset),
        scope:dialog.querySelector('[data-all]').checked?'all':'profile'})
      const response=await fetch('/api/browse/'+snapshot.snapshotId+'/pattern-catalog/'+requirement+'?'+params,{signal})
      if(!response.ok)throw Error('パタン一覧を取得できません。')
      const page=await response.json()
      if(ticket!==generation||signal.aborted)return
      total=page.total;pages.set(offset,page.items)
      // Keep the nearest pages and bound memory when scrolling large catalogs.
      const center=Math.floor(scroller.scrollTop/HEIGHT/PAGE)*PAGE
      while(pages.size>16){
        const farthest=[...pages.keys()].sort((a,b)=>Math.abs(b-center)-Math.abs(a-center))[0]
        pages.delete(farthest)
      }
    }catch(error){if(ticket===generation&&!signal.aborted){errors.add(offset);status.textContent=error.message+' 再検索してください。'}}
    finally{
      activeRequests--
      if(ticket===generation&&pending.get(offset)===request){pending.delete(offset);renderKey=''}
      if(controller&&!controller.signal.aborted){
        if(!total&&!pages.has(0))load(0)
        schedule()
      }
    }
  }
  function spacer(height){
    const tr=document.createElement('tr'),td=document.createElement('td')
    tr.setAttribute('aria-hidden','true');td.colSpan=columns.length;td.className='catalog-spacer'
    td.style.height=height+'px';tr.append(td);return tr
  }
  const topSpacer=spacer(0),bottomSpacer=spacer(0)
  function setSpacerHeight(node,height){
    const cell=node.firstElementChild,value=height+'px'
    if(cell.style.height!==value)cell.style.height=value
    return node
  }
  function row(item,i){
    const tr=document.createElement('tr');tr.className='catalog-row';tr.setAttribute('aria-rowindex',String(i+2))
    for(const [key] of columns){
      const td=document.createElement('td'),content=document.createElement('div')
      content.className='catalog-cell'
      if(key==='id'){
        const link=document.createElement('button');link.textContent=item.id
        link.dataset.catalogId=item.id;link.dataset.catalogIndex=String(i);link.tabIndex=-1
        link.onclick=async()=>{
          if(owner()!==requirement){status.textContent='対象要求が変わりました。開き直してください。';return}
          link.disabled=true
          try{if(await select(item.id,requirement))dialog.close()}
          catch(error){status.textContent=error.message}
          finally{link.disabled=false}
        }
        content.append(link)
      }else if(key==='verification'){
        const labels={pass:'PASS',fail:'FAIL',not_run:'未実行',stale:'旧版',demo:'DEMO',
          blocked:'保留',inconclusive:'判定不能',multiple:'複数実行'}
        const v=item.verification
        const verdict={pass:'PASS',fail:'FAIL',incomplete:'未完了',unknown:'未判定',NA:'適用外'}
        content.textContent=!v.profileApplicable?'現在のProfile対象外':'パタン判定 '+(verdict[v.verdict]||'未判定')+(v.recordedVerdict&&v.recordedVerdict!==v.verdict?' · 記録上 '+(verdict[v.recordedVerdict]||'未判定'):'')+' · 承認済み実装リンク '+v.approvedImplementationLinks+' · '+
          (Object.entries(v.checkpointStates).map(([state,count])=>(labels[state]||state)+' '+count).join(' / ')||'期待なし')
      }else content.textContent=Array.isArray(item[key])?item[key].join(' / ')+(key==='expected'&&item.expectedCount>2?' …':''):item[key]
      content.title=content.textContent;td.append(content);tr.append(td)
    }
    return tr
  }
  function render(){
    if(!controller||controller.signal.aborted)return
    const window=catalogWindow(scroller.scrollTop,viewportHeight,total,headerHeight)
    const {start,end,top,bottom}=window
    const needed=new Set()
    for(let i=start;i<end;i++)needed.add(Math.floor(i/PAGE)*PAGE)
    // Keep the initial request while the total is still unknown.
    if(total||pages.has(0))for(const [offset,request] of pending){
      if(!needed.has(offset)){request.abort();pending.delete(offset)}
    }
    for(const offset of needed)if(!pages.has(offset))load(offset)
    const key=[generation,start,end,[...needed].map(n=>pages.has(n)?'1':errors.has(n)?'E':'0').join('')].join(':')
    if(key===renderKey)return
    renderKey=key
    const focused=body.contains(document.activeElement)?document.activeElement.dataset.catalogId:null
    const nodes=[], nextRows=new Map()
    if(top)nodes.push(setSpacerHeight(topSpacer,top))
    for(let i=start;i<end;i++){
      const offset=Math.floor(i/PAGE)*PAGE,item=pages.get(offset)?.[i-offset]
      const kind=item|| (errors.has(offset)?'error':'loading'), old=mountedRows.get(i)
      let tr=old?.kind===kind?old.node:null
      if(!tr&&item)tr=row(item,i)
      else if(!tr){tr=document.createElement('tr');const td=document.createElement('td')
        td.colSpan=columns.length;td.className='catalog-placeholder';td.textContent=errors.has(offset)?'取得失敗':'取得中…'
        tr.append(td)}
      nodes.push(tr);nextRows.set(i,{kind,node:tr})
    }
    if(bottom)nodes.push(setSpacerHeight(bottomSpacer,bottom))
    // Keep overlapping rows attached. Moving them through a fragment would
    // discard focus and rebuild every cell on each small scroll.
    const retained=new Set(nodes)
    for(const child of [...body.children])if(!retained.has(child))child.remove()
    let cursor=body.firstChild
    for(const node of nodes){
      if(node===cursor)cursor=cursor.nextSibling
      else body.insertBefore(node,cursor)
    }
    mountedRows=nextRows
    const links=[...body.querySelectorAll('[data-catalog-id]')]
    const restore=catalogFocusTarget(links.map(node=>({id:node.dataset.catalogId,node})),focused)?.node
    const destination=focusIndex===null?null:links.find(node=>Number(node.dataset.catalogIndex)===focusIndex)
    const target=destination||restore
    const stop=target||links[0], previousStop=body.querySelector('[data-catalog-id][tabindex="0"]')
    if(previousStop!==stop){if(previousStop)previousStop.tabIndex=-1;if(stop)stop.tabIndex=0}
    // A pending keyboard move may complete after its page has loaded. Never
    // take focus back from a user who has moved to another control.
    if(destination&&(document.activeElement===scroller||document.activeElement===document.body)){
      focusIndex=null;destination.focus({preventScroll:true})
    }else if(restore&&document.activeElement===document.body)restore.focus({preventScroll:true})
    else if(focused&&document.activeElement===document.body)scroller.focus({preventScroll:true})
    if(focusIndex!==null&&errors.has(Math.floor(focusIndex/PAGE)*PAGE))focusIndex=null
    if(!errors.size)status.textContent=requirement+' · '+total+' 件'+(total?' · 表示 '+(start+1)+'–'+end:'')
    prev.disabled=scroller.scrollTop===0;next.disabled=end>=total
    scroller.querySelector('table').setAttribute('aria-rowcount',String(total+1))
  }
  button.onclick=()=>{requirement=owner();if(!requirement)return
    query='';input.value='';dialog.querySelector('[data-all]').checked=false
    sort='id';desc=false;headers();dialog.showModal();reset()}
  dialog.querySelector('[data-close]').onclick=()=>dialog.close()
  dialog.addEventListener('close',()=>{controller?.abort();cancelPending();if(frame)cancelAnimationFrame(frame);frame=0})
  dialog.querySelector('form').onsubmit=e=>{e.preventDefault();query=input.value.trim();reset()}
  dialog.querySelector('[data-all]').onchange=()=>{query=input.value.trim();reset()}
  scroller.addEventListener('scroll',schedule,{passive:true})
  scroller.addEventListener('focusin',event=>{
    const link=event.target.closest('[data-catalog-id]')
    if(link){
      const previous=body.querySelector('[data-catalog-id][tabindex="0"]')
      if(previous!==link){if(previous)previous.tabIndex=-1;link.tabIndex=0}
    }
  })
  dialog.addEventListener('focusin',event=>{
    if(!scroller.contains(event.target))focusIndex=null
  })
  scroller.addEventListener('pointerdown',()=>{focusIndex=null})
  scroller.addEventListener('keydown',event=>{
    if(event.isComposing||event.keyCode===229||event.ctrlKey||event.altKey||event.metaKey||event.shiftKey)return
    const link=event.target.closest('[data-catalog-id]')
    if(!link&&event.target!==scroller)return
    const index=focusIndex??(link?Number(link.dataset.catalogIndex):
      Math.min(total-1,Math.max(0,Math.floor((scroller.scrollTop-headerHeight)/HEIGHT))))
    const next=catalogRowDestination(index,event.key,total,viewportHeight/HEIGHT)
    if(next===null)return
    event.preventDefault()
    focusIndex=next
    const header=headerHeight
    const top=header+next*HEIGHT, bottom=top+HEIGHT
    if(top<scroller.scrollTop+header)scroller.scrollTop=top-header
    else if(bottom>scroller.scrollTop+viewportHeight)scroller.scrollTop=bottom-viewportHeight
    // Move focus to the scroll region while an unmounted row is loading.
    const mounted=[...body.querySelectorAll('[data-catalog-id]')].find(node=>Number(node.dataset.catalogIndex)===next)
    if(mounted){focusIndex=null;mounted.focus({preventScroll:true})}
    else {scroller.focus({preventScroll:true});schedule()}
  })
  const resizeObserver=new ResizeObserver(()=>{
    // Measure only on resize, avoiding synchronous layout reads on scroll.
    if(!dialog.open)return
    viewportHeight=scroller.clientHeight||400
    headerHeight=head.getBoundingClientRect().height||32
    renderKey=''
    schedule()
  })
  resizeObserver.observe(scroller)
  resizeObserver.observe(head)
  prev.onclick=()=>scroller.scrollBy(0,-PAGE*HEIGHT)
  next.onclick=()=>scroller.scrollBy(0,PAGE*HEIGHT)
}
