import {yieldToEventLoop} from '../../services/cooperative-yield.mjs'
// Page large task catalogs without creating an option for every artifact.
export async function buildTaskCatalogs(records,profile,{
  yieldControl=yieldToEventLoop,current=()=>true
}={}){
  const catalogs=Object.fromEntries(['rtl','spec','source','verify','pattern','trace'].map(key=>
    [key,{rows:[],byId:new Map()}]))
  const sourceKinds=new Set(['spec','rtl','sva','checker','coverage','test','uvm','constraint'])
  const verifyKinds=new Set(['sva','checker','coverage','test','uvm'])
  function add(key,id,label){
    const item={id,label,search:(id+' '+label).toLocaleLowerCase()}
    catalogs[key].rows.push(item);catalogs[key].byId.set(id,item)
  }
  for(let i=0;i<records.length;i++){
    if(i&&i%1024===0){await yieldControl();if(!current())return null}
    const item=records[i]
    if(item.kind==='Artifact'){
      const kind=item.artifactKind, label=item.path||item.id
      if(kind==='rtl')add('rtl',item.id,label)
      if(kind==='spec')add('spec',item.id,label)
      if(sourceKinds.has(kind))add('source',item.id,label)
      if(verifyKinds.has(kind))add('verify',item.id,label)
    }else if(item.kind==='VerificationPattern'&&item.lifecycle!=='deprecated'&&item.profiles?.includes(profile))
      add('pattern',item.id,item.id+' · '+item.title)
    else if(item.kind==='Trace'&&item.relation==='implemented_by')
      add('trace',item.id,item.id+' · '+item.from.id+' → '+item.to.id)
  }
  return current()?catalogs:null
}

export async function taskCatalogPage(items,query,start=0,size=50,isCurrent=()=>true,
  yieldControl=yieldToEventLoop){
  const needle=query.trim().toLocaleLowerCase(), rows=[]
  let cursor=start
  for(;cursor<items.length;cursor++){
    if(cursor>start&&(cursor-start)%4096===0){await yieldControl();if(!isCurrent())return null}
    const item=items[cursor]
    if(needle&&!item.search.includes(needle))continue
    if(rows.length===size)return {rows,next:cursor}
    rows.push(item)
  }
  return isCurrent()?{rows,next:null}:null
}

export function taskPicker(select){
  const controls=document.createElement('div'), search=document.createElement('input')
  const prev=document.createElement('button'), next=document.createElement('button')
  const count=document.createElement('small'), selected=document.createElement('div')
  controls.className='task-catalog-controls';search.type='search';search.placeholder='一覧を検索'
  const label=select.hasAttribute('data-artifact')?'対象ファイル':select.hasAttribute('data-pattern')?'検証パタン':'レビューリンク'
  search.setAttribute('aria-label',label+'を検索');prev.textContent='前へ';next.textContent='次へ'
  controls.append(search,prev,next,count,selected)
  select.closest('label').after(controls)
  let items=[], byId=new Map(), chosen=new Set(), page=[], cursor=0, following=null, history=[], ticket=0
  let remote=null, chooseFirst=false, controller=null
  function showSelected(){
    selected.replaceChildren()
    if(!select.multiple){count.textContent=chosen.size?'選択中 · '+(byId.get([...chosen][0])?.label||''):'';return}
    count.textContent=`選択 ${chosen.size} / 64`
    for(const id of chosen){
      const remove=document.createElement('button');remove.type='button'
      remove.textContent=(byId.get(id)?.label||id)+' ×'
      remove.onclick=()=>{chosen.delete(id);for(const option of select.options)if(option.value===id)option.selected=false;showSelected()}
      selected.append(remove)
    }
  }
  async function load(){
    const current=++ticket
    controller?.abort()
    let result
    try{
      if(remote){
        controller=new AbortController()
        result=await remote(search.value,cursor,controller.signal)
      }else result=await taskCatalogPage(items,search.value,cursor,50,()=>current===ticket)
    }catch(error){
      if(current===ticket&&error.name!=='AbortError')count.textContent='一覧を取得できません。再検索してください。'
      return
    }
    if(!result||current!==ticket)return
    if(remote){
      byId=new Map([...chosen].filter(id=>byId.has(id)).map(id=>[id,byId.get(id)]))
      for(const item of result.rows)byId.set(item.id,item)
      if(chooseFirst){chosen=new Set(result.rows.length?[result.rows[0].id]:[]);chooseFirst=false}
    }
    page=result.rows;following=result.next
    select.replaceChildren(...page.map(item=>{const option=new Option(item.label,item.id)
      option.selected=chosen.has(item.id);return option}))
    if(!select.multiple)select.selectedIndex=page.findIndex(item=>chosen.has(item.id))
    prev.disabled=!history.length;next.disabled=following===null;showSelected()
  }
  select.onchange=()=>{
    if(select.multiple){
      for(const item of page)chosen.delete(item.id)
      for(const option of select.selectedOptions){if(chosen.size<64)chosen.add(option.value);else option.selected=false}
    }else if(select.value){chosen=new Set([select.value])}
    showSelected()
  }
  search.oninput=()=>{cursor=0;history=[];load()}
  prev.onclick=()=>{if(history.length){cursor=history.pop();load()}}
  next.onclick=()=>{if(following!==null){history.push(cursor);cursor=following;load()}}
  return {
    set(rows,{multiple=false,initial=false,lookup=null}={}){
      remote=null;items=rows;byId=lookup||new Map(rows.map(item=>[item.id,item]));select.multiple=multiple
      chosen=new Set(initial&&rows.length?[rows[0].id]:[])
      search.value='';cursor=0;history=[];load()
    },
    setRemote(loader,{initial=false}={}){
      remote=loader;byId=new Map();chosen=new Set();chooseFirst=initial;select.multiple=false
      search.value='';cursor=0;history=[];load()
    },
    values(){return [...chosen]},
    value(){return [...chosen][0]||''},
    show(visible){controls.hidden=!visible},
    disable(value){for(const node of controls.querySelectorAll('input,button'))node.disabled=value;select.disabled=value}
  }
}
export function taskPageWindow(length,offset,size=20){
  if(!Number.isSafeInteger(length)||length<0||!Number.isSafeInteger(offset)||!Number.isSafeInteger(size)||size<1)throw RangeError('Invalid page')
  const start=Math.min(Math.max(0,Math.floor(offset/size)*size),Math.max(0,Math.floor((length-1)/size)*size))
  return {start,end:Math.min(start+size,length),previous:start>0,next:start+size<length}
}
