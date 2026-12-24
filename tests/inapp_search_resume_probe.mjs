// Runs in the embedded browser against the real Workbench and local Core.
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms))
async function waitFor(check){
  for(let i=0;i<200;i++){const value=check();if(value)return value;await sleep(100)}
  throw Error('Timed out waiting for Workbench')
}
function globalSearch(){
  document.body.dispatchEvent(new KeyboardEvent('keydown',{
    key:'f',ctrlKey:true,shiftKey:true,bubbles:true,cancelable:true}))
}
const report=document.createElement('output')
report.style.cssText='position:fixed;bottom:8px;left:8px;z-index:99999;background:#172433;color:white;padding:8px'
document.body.append(report)
try{
  await waitFor(()=>document.querySelector('#jump')?.value&&document.querySelector('#spec .row,#spec .raw'))
  if(document.querySelector('#source-search'))throw Error('Search loaded eagerly')
  globalSearch()
  const dialog=await waitFor(()=>document.querySelector('#source-search[open]'))
  const input=dialog.querySelector('form input:not([data-file-filter])')
  input.value='rd'
  input.dispatchEvent(new Event('input',{bubbles:true}))
  dialog.querySelector('form').requestSubmit()
  const result=await waitFor(()=>dialog.querySelector('[data-results] button'))
  const original=result.textContent
  const results=dialog.querySelector('[data-results]')
  results.scrollTop=120
  const scroll=results.scrollTop
  if(!scroll)throw Error('Expected a scrollable result list')
  result.click()
  await waitFor(()=>!dialog.open)
  globalSearch()
  const restore=await waitFor(()=>dialog.open&&!dialog.querySelector('[data-restore]').hidden&&
    dialog.querySelector('[data-restore]'))
  restore.click()
  const restored=await waitFor(()=>dialog.querySelector('[data-results] button'))
  if(input.value!=='rd'||restored.textContent!==original||Math.abs(results.scrollTop-scroll)>1)
    throw Error('Search state differs')
  report.textContent='PASS · global search restored after source jump'
}catch(error){report.textContent='FAIL · '+error.message}
