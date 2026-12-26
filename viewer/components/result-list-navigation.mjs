// Search inputs keep their editing keys. ArrowDown enters the results, and
// ArrowUp from the first result returns to the search field.
export function resultListDestination(count,index,key,pageSize=10){
  if(count<1||!Number.isInteger(index)||index< -1||index>=count)return null
  if(index===-1)return key==='ArrowDown'?0:null
  if(key==='ArrowUp')return index===0?-1:index-1
  if(key==='ArrowDown')return Math.min(count-1,index+1)
  if(key==='Home')return 0
  if(key==='End')return count-1
  const page=Number.isFinite(pageSize)?Math.max(1,Math.floor(pageSize)):1
  if(key==='PageUp')return Math.max(0,index-page)
  if(key==='PageDown')return Math.min(count-1,index+page)
  return null
}

export function bindResultListNavigation(input,results,{enabled=()=>true}={}){
  const onKey=event=>{
    if(!enabled()||event.defaultPrevented||event.isComposing||event.keyCode===229||event.ctrlKey||event.metaKey||event.altKey||event.shiftKey)return
    const buttons=[...results.querySelectorAll('button:not([disabled])')]
    const index=event.target===input?-1:buttons.indexOf(event.target)
    if(index===-1&&event.target!==input)return
    const next=resultListDestination(buttons.length,index,event.key)
    if(next===null)return
    event.preventDefault()
    ;(next===-1?input:buttons[next]).focus()
  }
  input.addEventListener('keydown',onKey)
  results.addEventListener('keydown',onKey)
  return ()=>{input.removeEventListener('keydown',onKey);results.removeEventListener('keydown',onKey)}
}
