import {createRelatedStepQueue} from '../../state/related-step-queue.mjs'

// Browse the artifacts referenced by one requirement without loading all anchors.
// A range selection must retain its exact anchor when switching files. A file
// selection alone has no range and uses the file's first registered line.
export function specFileJump(file,anchor){
  const span=anchor?.snapshot?.span
  if(!anchor?.valid||anchor.artifact!==file?.id||!span||
    ![span.startLine,span.startColumn,span.endLine,span.endColumn].every(n=>Number.isSafeInteger(n)&&n>0)||
    span.endLine<span.startLine||(span.endLine===span.startLine&&span.endColumn<=span.startColumn))return null
  return anchor
}

// Navigate the registered ranges in file order, including page boundaries.
// The file query is part of the cursor so a filtered list stays consistent.
export async function specRangeNeighbor(cursor,direction,{files,locations}){
  if(!cursor||![-1,1].includes(direction))return null
  let {fileIndex,rangeIndex,file,fileTotal,rangeTotal,query}=cursor
  rangeIndex+=direction
  if(rangeIndex<0||rangeIndex>=rangeTotal){
    fileIndex+=direction
    if(fileIndex<0||fileIndex>=fileTotal)return null
    file=await files(fileIndex,query)
    if(!file||!file.count)return null
    rangeTotal=file.count
    rangeIndex=direction>0?0:rangeTotal-1
  }
  const anchor=await locations(file.id,rangeIndex)
  if(!specFileJump(file,anchor))return null
  return {...cursor,file,fileIndex,rangeIndex,rangeTotal,anchor}
}

export function setupSpecFiles({button,endpoint,locationsEndpoint,unresolvedEndpoint,getOwner,choose,request=fetch}){
  const dialog=document.createElement('dialog')
  dialog.setAttribute('aria-label','関連仕様ファイル')
  dialog.innerHTML=`<header><strong>関連仕様ファイル</strong><button data-close>閉じる</button></header>
    <form><label>パス・ID <input type="search" maxlength="128"></label><button>検索</button></form>
    <p role="status"></p><button data-unresolved hidden>未解決の参照</button><button data-back hidden>ファイル一覧へ</button><div data-results></div>
    <nav><button data-prev>前へ</button><button data-next>次へ</button></nav>`
  document.body.append(dialog)
  const part=selector=>dialog.querySelector(selector)
  let controller=null,owner=null,start=0,query='',selectedFile=null,fileOffset=0,unresolvedView=false
  let cursor=null,neighborRequest=null
  const navigation=document.createElement('nav'),previous=document.createElement('button'),next=document.createElement('button')
  navigation.className='spec-range-navigation'
  const position=document.createElement('small')
  navigation.setAttribute('aria-label','関連仕様範囲の移動');navigation.hidden=true
  position.setAttribute('aria-live','polite');position.setAttribute('aria-atomic','true')
  previous.type=next.type='button';previous.textContent='前の仕様範囲';next.textContent='次の仕様範囲'
  navigation.append(previous,position,next);button.after(navigation)
  const syncNavigation=()=>{navigation.hidden=!cursor||button.hidden}
  new MutationObserver(syncNavigation).observe(button,{attributes:true,attributeFilter:['hidden']})
  function clearCursor(){steps.reset();neighborRequest=null;cursor=null;navigation.hidden=true}
  function setCursor(value){
    cursor=value;syncNavigation()
    if(!value)return
    position.textContent=value.file.path+' · ファイル '+(value.fileIndex+1)+' / '+value.fileTotal+
      ' · 範囲 '+(value.rangeIndex+1)+' / '+value.rangeTotal
    previous.disabled=value.fileIndex===0&&value.rangeIndex===0
    next.disabled=value.fileIndex===value.fileTotal-1&&value.rangeIndex===value.rangeTotal-1
  }
  async function move(direction){
    if(!cursor||getOwner()!==cursor.owner)return false
    const requestController=neighborRequest=new AbortController(), signal=requestController.signal, current=cursor
    const page=async(url)=>{const response=await request(url,{signal});if(!response.ok)throw Error('仕様範囲を取得できません。');return response.json()}
    try{
      const target=await specRangeNeighbor(current,direction,{
        files:async(index,q)=>{const offset=Math.floor(index/50)*50
          const data=await page(endpoint+current.owner+'?'+new URLSearchParams({start:String(offset),q}))
          return data.items[index-offset]},
        locations:async(file,index)=>{const offset=Math.floor(index/50)*50
          const data=await page(locationsEndpoint+current.owner+'?'+new URLSearchParams({artifact:file,start:String(offset)}))
          return data.items[index-offset]}
      })
      if(signal.aborted||getOwner()!==current.owner||cursor!==current)return false
      if(!target)return false
      setCursor(target);choose(current.owner,target.file,target.anchor)
      return true
    }catch(error){if(!signal.aborted&&cursor===current)throw error;return false}
    finally{if(neighborRequest===requestController)neighborRequest=null}
  }
  const steps=createRelatedStepQueue({context:()=>cursor?.owner||'',move,
    cancel:()=>neighborRequest?.abort(),
    boundary:direction=>{position.textContent=(direction>0?'次':'前')+'の仕様範囲を取得できません。'},
    error:error=>{position.textContent=error.message}})
  previous.onclick=()=>steps.enqueue(-1);next.onclick=()=>steps.enqueue(1)
  window.addEventListener('sael:requirement-change',clearCursor)
  const stop=()=>{controller?.abort();controller=null}
  async function load(offset=0){
    unresolvedView=false
    stop();controller=new AbortController()
    const signal=controller.signal
    start=offset;fileOffset=offset;selectedFile=null
    part('[data-back]').hidden=true
    part('[data-unresolved]').hidden=true
    part('[data-results]').replaceChildren()
    part('[data-prev]').disabled=part('[data-next]').disabled=true
    part('[role=status]').textContent='取得中…'
    try{
      const response=await request(endpoint+owner+'?'+new URLSearchParams({start:String(start),q:query}),{signal})
      if(!response.ok)throw Error('関連仕様ファイルを取得できません。')
      const page=await response.json()
      if(signal.aborted||!dialog.open)return
      part('[role=status]').textContent=owner+' · '+page.total+' ファイル'+
        (Number.isSafeInteger(page.totalRanges)?' · '+page.totalRanges+' 範囲':'')
      const unresolved=part('[data-unresolved]')
      unresolved.hidden=!unresolvedEndpoint||!page.unresolvedCount
      unresolved.textContent='未解決・無効な参照 '+(page.unresolvedCount||0)+' 件（全体）'
      for(const [index,file] of page.items.entries()){
        const row=document.createElement('p'), link=document.createElement('button')
        link.textContent=file.path+' · '+file.id+' · '+file.count+' 範囲'
        link.onclick=()=>{if(getOwner()===owner){clearCursor();dialog.close();choose(owner,file)}}
        const ranges=document.createElement('button')
        ranges.textContent='範囲一覧'
        ranges.onclick=()=>loadLocations(file,0,{fileIndex:offset+index,fileTotal:page.total,query})
        row.append(link,ranges);part('[data-results]').append(row)
      }
      part('[data-prev]').disabled=start===0
      part('[data-next]').disabled=start+50>=page.total
    }catch(error){if(!signal.aborted)part('[role=status]').textContent=error.message}
  }
  let filePosition=null
  async function loadUnresolved(offset=0){
    stop();controller=new AbortController()
    const signal=controller.signal
    unresolvedView=true;selectedFile=null;start=offset
    part('[data-back]').hidden=false;part('[data-unresolved]').hidden=true
    part('[data-results]').replaceChildren()
    part('[data-prev]').disabled=part('[data-next]').disabled=true
    try{
      const response=await request(unresolvedEndpoint+owner+'?'+new URLSearchParams({start:String(offset),unresolved:'1'}),{signal})
      if(!response.ok)throw Error('未解決の参照を取得できません。')
      const page=await response.json()
      if(signal.aborted||!dialog.open)return
      part('[role=status]').textContent='未解決・無効な参照 '+(page.total?offset+1:0)+'–'+(offset+page.items.length)+' / '+page.total
      for(const item of page.items){
        const row=document.createElement('p')
        row.textContent=[item.id,item.state==='missing'?'参照先なし':'無効なアンカー',item.artifact].filter(Boolean).join(' · ')
        part('[data-results]').append(row)
      }
      part('[data-prev]').disabled=offset===0;part('[data-next]').disabled=offset+50>=page.total
    }catch(error){if(!signal.aborted)part('[role=status]').textContent=error.message}
  }
  async function loadLocations(file,offset=0,position=filePosition){
    stop();controller=new AbortController()
    const signal=controller.signal
    selectedFile=file;filePosition=position;start=offset
    part('[data-back]').hidden=false
    part('[data-results]').replaceChildren()
    part('[data-prev]').disabled=part('[data-next]').disabled=true
    part('[role=status]').textContent='範囲を取得中…'
    try{
      const params=new URLSearchParams({artifact:file.id,start:String(offset)})
      const response=await request(locationsEndpoint+owner+'?'+params,{signal})
      if(!response.ok)throw Error('仕様範囲を取得できません。')
      const page=await response.json()
      if(signal.aborted||!dialog.open)return
      part('[role=status]').textContent=file.path+' · '+(page.total?offset+1:0)+'–'+
        (offset+page.items.length)+' / '+page.total
      for(const [index,anchor] of page.items.entries()){
        const span=anchor.snapshot.span, row=document.createElement('p'), link=document.createElement('button')
        link.textContent=anchor.id+' · L'+span.startLine+':'+span.startColumn+'–'+span.endLine+':'+span.endColumn
        link.onclick=()=>{
          const jump=specFileJump(file,anchor)
          if(getOwner()===owner&&jump){
            steps.reset()
            setCursor({...position,owner,file,anchor:jump,rangeIndex:offset+index,rangeTotal:page.total})
            dialog.close();choose(owner,file,jump)
          }
        }
        row.append(link);part('[data-results]').append(row)
      }
      part('[data-prev]').disabled=offset===0
      part('[data-next]').disabled=offset+50>=page.total
    }catch(error){if(!signal.aborted)part('[role=status]').textContent=error.message}
  }
  button.onclick=()=>{
    owner=getOwner()
    if(!owner)return
    query='';part('input').value=''
    dialog.showModal();load()
  }
  part('[data-close]').onclick=()=>dialog.close()
  dialog.addEventListener('close',stop)
  part('form').onsubmit=event=>{event.preventDefault();query=part('input').value.trim();load()}
  part('[data-back]').onclick=()=>load(fileOffset)
  part('[data-unresolved]').onclick=()=>loadUnresolved()
  part('[data-prev]').onclick=()=>unresolvedView?loadUnresolved(Math.max(0,start-50)):selectedFile?loadLocations(selectedFile,Math.max(0,start-50)):load(Math.max(0,start-50))
  part('[data-next]').onclick=()=>unresolvedView?loadUnresolved(start+50):selectedFile?loadLocations(selectedFile,start+50):load(start+50)
  return dialog
}
