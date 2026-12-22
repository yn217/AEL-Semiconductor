// AT-007: exercise the actual Workbench in the embedded browser.
const checks=[]
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms))
const find=s=>document.querySelector(s)
async function wait(test,label){
  const until=performance.now()+30000
  while(performance.now()<until){if(test()){checks.push({check:label,passed:true});return}await pause(25)}
  throw Error(label)
}
const original=window.fetch.bind(window), order=[]
let release, sequence=0, enabled=false
const first=new Promise(resolve=>{release=resolve})
window.fetch=async(input,options={})=>{
  if(!enabled||!String(input).includes('/api/lines/'))return original(input,options)
  const n=++sequence
  const response=await original(input,{...options,signal:undefined})
  if(n===1)await first
  order.push(n)
  return response
}
try{
  await import('/app/app.js')
  await wait(()=>find('#jump')?.options.length>1,'Requirement list loaded')
  const select=find('#jump'), ids=[...select.options].map(o=>o.value)
  enabled=true
  for(let i=0;i<100;i++){
    select.value=ids[i%ids.length]
    select.dispatchEvent(new Event('change',{bubbles:true}))
    await new Promise(requestAnimationFrame)
  }
  const final=select.value
  await wait(()=>find('#status')?.textContent.includes(final)&&find('#spec .raw.selected'),
    'Final requirement painted after 100 selections')
  await wait(()=>order.some(n=>n>1),'Later source response arrived first')
  const selected=()=>[...document.querySelectorAll('#spec .raw.selected')]
    .map(row=>[row.dataset.sourceLine,row.textContent])
  const before=JSON.stringify(selected())
  release()
  await wait(()=>order.includes(1),'Delayed response delivered')
  await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))
  if(!find('#status')?.textContent.includes(final)||JSON.stringify(selected())!==before)
    throw Error('Delayed response changed the final selection')
  checks.push({check:'Delayed response discarded without repaint',passed:true})
}catch(error){checks.push({check:error.message,passed:false})}
finally{release();window.fetch=original}
const snapshot=await (await original('/api/snapshot')).json()
await original('/__probe/result',{method:'POST',headers:{'Content-Type':'application/json'},
  body:JSON.stringify({checks,passed:checks.every(c=>c.passed),snapshotId:snapshot.snapshotId,
    viewport:[innerWidth,innerHeight]})})
