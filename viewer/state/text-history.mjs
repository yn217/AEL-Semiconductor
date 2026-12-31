// Bounded text history for local drafts. Consecutive typing is grouped.
export function createTextHistory({maxBytes=2*1024*1024,maxEntries=64,groupMs=500,now=()=>Date.now()}={}){
  if(!Number.isSafeInteger(maxBytes)||maxBytes<0||!Number.isSafeInteger(maxEntries)||maxEntries<2||
    !Number.isFinite(groupMs)||groupMs<0)throw RangeError('Invalid history limits')
  let entries=[],index=-1,bytes=0,lastTime=-Infinity,grouping=false
  const size=text=>text.length*2
  function reset(text){
    entries=[text];index=0;bytes=size(text);lastTime=-Infinity;grouping=false
  }
  function push(text,{group=true}={}){
    if(typeof text!=='string')throw TypeError('Text required')
    if(index<0){reset(text);return}
    if(entries[index]===text)return
    while(entries.length>index+1)bytes-=size(entries.pop())
    const time=now()
    if(group&&grouping&&index>0&&time-lastTime<=groupMs){
      bytes-=size(entries[index]);entries[index]=text;bytes+=size(text)
    }else{entries.push(text);index++;bytes+=size(text)}
    while(entries.length>1&&(entries.length>maxEntries||bytes>maxBytes)){
      bytes-=size(entries.shift());index--
    }
    lastTime=time;grouping=group
  }
  return {reset,push,undo(){grouping=false;return index>0?entries[--index]:null},
    redo(){grouping=false;return index+1<entries.length?entries[++index]:null},
    get canUndo(){return index>0},get canRedo(){return index+1<entries.length}}
}

export function bindTextHistory(field,onChange){
  const history=createTextHistory(),undo=document.createElement('button'),redo=document.createElement('button')
  undo.type=redo.type='button';undo.textContent='取り消し';redo.textContent='やり直し'
  function update(){undo.disabled=field.disabled||!history.canUndo;redo.disabled=field.disabled||!history.canRedo}
  function move(direction){
    if(field.disabled)return
    const value=history[direction]()
    if(value!==null){field.value=value;onChange()}update()
  }
  field.addEventListener('input',()=>{history.push(field.value);update()})
  field.addEventListener('keydown',event=>{
    if(event.defaultPrevented||event.isComposing||event.keyCode===229||!(event.ctrlKey||event.metaKey)||event.altKey)return
    const key=event.key.toLowerCase()
    if(key==='z'||key==='y'){
      event.preventDefault();move(key==='y'||event.shiftKey?'redo':'undo')
    }
  })
  undo.onclick=()=>move('undo');redo.onclick=()=>move('redo');update()
  return {undo,redo,reset(text){history.reset(text);update()},
    record(text){history.push(text,{group:false});update()}}
}
