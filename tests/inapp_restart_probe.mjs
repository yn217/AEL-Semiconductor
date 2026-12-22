// Exercise the real Workbench against a simulated Core instance change.
import {request} from '/services/connection.mjs'

const checks=[]
const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms))
function check(value,label){
  checks.push({check:label,passed:!!value})
  if(!value)throw Error(label)
}
async function until(predicate){
  const deadline=performance.now()+20000
  while(performance.now()<deadline){
    if(predicate())return
    await wait(50)
  }
  throw Error('Timed out waiting for restart warning')
}
let snapshotId=null
try{
  snapshotId=(await (await fetch('/api/snapshot')).json()).snapshotId
  const warning=document.querySelector('#connection-warning')
  await until(()=>warning?.hidden)
  check(warning.hidden,'Initial connection online')
  const response=await fetch('/__probe/restart',{method:'POST'})
  check(response.ok,'Simulated Core restart requested')
  await until(()=>!warning.hidden&&warning.textContent.includes('再起動'))
  check(warning.textContent.includes('再読込'),'Restart requires reload')
  check(document.querySelector('#connection-retry').textContent==='再読込','Reload action available')
  let rejected=false
  try{await request('/__probe/never',{method:'POST'})}catch{rejected=true}
  check(rejected,'Writes blocked after restart with unchanged snapshot')
}catch(error){
  checks.push({check:error.message,passed:false})
}
await fetch('/__probe/result',{method:'POST',headers:{'Content-Type':'application/json'},
  body:JSON.stringify({checks,passed:checks.every(c=>c.passed),snapshotId})})
