const checks=[]
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms))
async function wait(test,label){
  const end=performance.now()+30000
  while(performance.now()<end){if(test()){checks.push({check:label,passed:true});return}await pause(50)}
  throw Error(label)
}
try{
  await wait(()=>document.querySelector('#jump option'),'Workbench ready')
  const {createIntervalWindow}=await import('/interval-window.mjs')
  let reads=0
  const index=createIntervalWindow(Array.from({length:100000},(_,ordinal)=>({
    get start(){reads++;return 100000-ordinal},end:100001,ordinal
  })))
  reads=0
  const visible=[]
  for(const row of index.iterate(100000,100000)){
    visible.push(row.ordinal)
    if(visible.length===8)break
  }
  if(reads>=500||visible.join()!=='0,1,2,3,4,5,6,7')throw Error('Dense interval lookup')
  checks.push({check:'Dense interval lookup',passed:true})
  const theme=document.querySelector('#theme'), original=document.body.classList.contains('light')
  theme.click()
  await wait(()=>document.body.classList.contains('light')!==original,'Alternate theme displayed')
  theme.click()
  await wait(()=>document.body.classList.contains('light')===original,'Original theme restored')
}catch(error){checks.push({check:error.message,passed:false})}
const snapshot=await (await fetch('/api/snapshot')).json()
await fetch('/__probe/result',{method:'POST',headers:{'Content-Type':'application/json'},
  body:JSON.stringify({checks,passed:checks.every(c=>c.passed),viewport:[innerWidth,innerHeight],snapshotId:snapshot.snapshotId})})
