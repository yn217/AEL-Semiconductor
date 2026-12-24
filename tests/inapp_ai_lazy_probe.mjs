const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms))
async function waitFor(check){
  for(let i=0;i<200;i++){const value=check();if(value)return value;await sleep(100)}
  throw Error('Timed out waiting for Workbench')
}
const report=document.createElement('output')
report.style.cssText='position:fixed;bottom:8px;left:8px;z-index:99999;background:#172433;color:white;padding:8px'
document.body.append(report)
try{
  const jump=await waitFor(()=>{const el=document.querySelector('#jump');return el?.value&&document.querySelector('#ai-dock-toggle')&&el})
  if(document.querySelector('#ai-review-dock'))throw Error('AI dock loaded eagerly')
  const context=await (await fetch('/api/snapshot')).json()
  window.dispatchEvent(new CustomEvent('sael:ai-review',{detail:{
    snapshotId:context.snapshotId,profileId:context.profileId,requirementId:jump.value,
    targetId:'TEST-TRACE',inputDigest:'test',modelId:'probe',verdict:'insufficient',
    summary:'Browser probe candidate',limitations:[],findings:[]
  }}))
  await waitFor(()=>{const el=document.querySelector('#ai-review-dock');return el&&!el.hidden&&el.textContent.includes('Browser probe candidate')})
  report.textContent='PASS · AI notification initializes and displays review'
}catch(error){report.textContent='FAIL · '+error.message}
