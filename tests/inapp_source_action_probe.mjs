const checks=[]
const find=s=>document.querySelector(s)
const wait=async(test,label)=>{
  const end=performance.now()+20000
  while(performance.now()<end){
    const value=test()
    if(value)return value
    await new Promise(resolve=>setTimeout(resolve,50))
  }
  throw Error('Timeout: '+label)
}
const check=(value,label)=>{
  checks.push({check:label,passed:!!value})
  if(!value)throw Error(label)
}
function selectRow(row){
  const walker=document.createTreeWalker(row,NodeFilter.SHOW_TEXT)
  let node
  while((node=walker.nextNode())){
    if(row.firstChild.contains(node)||node.textContent.trim().length<4)continue
    const range=document.createRange()
    range.setStart(node,0);range.setEnd(node,Math.min(4,node.length))
    const selection=window.getSelection()
    selection.removeAllRanges();selection.addRange(range)
    return
  }
  throw Error('No selectable source text')
}
try{
  await wait(()=>find('#manual-requirement[data-source-selection-action]')&&find('#rtl .row'),'source ready')
  const manual=find('#manual-requirement')
  selectRow(find('#rtl .row'))
  manual.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true}))
  window.getSelection().removeAllRanges()
  manual.dispatchEvent(new PointerEvent('pointercancel',{bubbles:true}))
  manual.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}))
  manual.click()
  check(!find('#manual-requirement-dialog')&&find('#notice').textContent.includes('仕様本文'),
    'Canceled RTL selection cannot create a specification requirement')
  find('#source-format').click()
  const row=await wait(()=>[...document.querySelectorAll('#spec .raw')].find(r=>r.textContent.trim().length>12&&!r.classList.contains('md-rendered')),'raw specification')
  selectRow(row)
  manual.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true}))
  manual.click()
  await wait(()=>find('#manual-requirement-dialog[open]'),'manual requirement dialog')
  check(true,'Fresh specification selection opens the draft dialog')
  find('#manual-requirement-dialog [data-close]').click()
  await wait(()=>!find('#manual-requirement-dialog'),'dialog closed')
  check(true,'Draft dialog closes without saving')
}catch(error){checks.push({check:String(error.message),passed:false})}
window.getSelection()?.removeAllRanges()
let snapshotId=null
try{snapshotId=(await (await fetch('/api/snapshot')).json()).snapshotId}catch{}
const result={scope:'Source selection action cancellation (synthetic events)',checks,
  passed:checks.every(c=>c.passed),viewport:[innerWidth,innerHeight],snapshotId}
await fetch('/__probe/result',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(result)})
const status=document.createElement('p')
status.textContent='選択範囲操作 '+(result.passed?'PASS':'FAIL')
document.querySelector('footer')?.append(status)
