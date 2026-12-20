const checks=[]
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms))
const find=s=>document.querySelector(s)
async function wait(test,label){
  const end=performance.now()+45000
  while(performance.now()<end){if(test()){checks.push({check:label,passed:true});return}await pause(50)}
  throw Error(label)
}
try{
  await wait(()=>find('#jump option'),'Workbench ready')
  const jump=find('#jump')
  jump.value='REQ-FIFO-002'
  jump.dispatchEvent(new Event('change',{bubbles:true}))
  await wait(()=>find('#review-open'),'Review action available')
  find('#review-open').click()
  await wait(()=>find('#review-target option[value="TR-RTL-002"]'),'Trace available')
  const target=find('#review-target')
  target.value='TR-RTL-002'
  target.dispatchEvent(new Event('change',{bubbles:true}))
  const search=()=>[...document.querySelectorAll('#review-preview button')]
    .find(b=>b.textContent==='旧原文から一致範囲を探索')
  await wait(search,'Unresolved source offers relocation')
  search().click()
  await wait(()=>[...document.querySelectorAll('#review-preview button')]
    .some(b=>b.textContent.startsWith('候補 ')),'Exact text candidate displayed')
  const theme=find('#theme'), light=document.body.classList.contains('light')
  theme.click()
  await wait(()=>document.body.classList.contains('light')!==light,'Alternate theme displayed')
  theme.click()
  await wait(()=>document.body.classList.contains('light')===light,'Original theme restored')
}catch(error){checks.push({check:error.message,passed:false})}
const snapshot=await (await fetch('/api/snapshot')).json()
await fetch('/__probe/result',{method:'POST',headers:{'Content-Type':'application/json'},
  body:JSON.stringify({checks,passed:checks.every(c=>c.passed),viewport:[innerWidth,innerHeight],snapshotId:snapshot.snapshotId})})
