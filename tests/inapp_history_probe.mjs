// AT-019: real search, matrix and history navigation in the embedded browser.
const checks=[], find=s=>document.querySelector(s)
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms))
async function wait(test,label){
  const until=performance.now()+30000
  while(performance.now()<until){if(test()){checks.push({check:label,passed:true});return}await pause(25)}
  throw Error(label)
}
function input(el,value){el.value=value;el.dispatchEvent(new Event('input',{bubbles:true}))}
function state(){
  return {requirement:find('#jump')?.value,comparison:find('#right-kind')?.value,
    profile:new URLSearchParams(location.hash.slice(1)).get('profile'),
    specTab:find('#spec-tabs button.on')?.textContent,artifactTab:find('#artifact-tabs button.on')?.textContent}
}
try{
  await import('/app/app.js')
  await wait(()=>find('#jump')?.options.length>1&&find('#spec .raw'),'Workbench loaded')
  document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'p',ctrlKey:true,bubbles:true,cancelable:true}))
  await wait(()=>find('#quick-open')?.open,'Quick search opened')
  input(find('#quick-open input'),'REQ-FIFO-002')
  await wait(()=>[...document.querySelectorAll('#quick-open [data-results] button')]
    .find(b=>b.textContent.includes('REQ-FIFO-002')),'Requirement search result')
  ;[...document.querySelectorAll('#quick-open [data-results] button')]
    .find(b=>b.textContent.includes('REQ-FIFO-002')).click()
  await wait(()=>state().requirement==='REQ-FIFO-002'&&new URLSearchParams(location.hash.slice(1)).get('req')==='REQ-FIFO-002',
    'Search selected requirement')
  const before=state()
  await wait(()=>find('#matrix-open'),'Matrix command available')
  find('#matrix-open').click()
  await wait(()=>find('#matrix')?.open,'Matrix opened')
  input(find('#matrix input[type=search]'),'REQ-FIFO-003-A')
  const row=()=>[...document.querySelectorAll('#matrix tbody tr')].find(r=>r.textContent.includes('REQ-FIFO-003-A'))
  await wait(()=>[...row()?.querySelectorAll('button')||[]].find(b=>b.textContent==='仕様とパタンを比較'),
    'Filtered matrix row available')
  ;[...row().querySelectorAll('button')].find(b=>b.textContent==='仕様とパタンを比較').click()
  await wait(()=>!find('#matrix').open&&state().requirement==='REQ-FIFO-003-A'&&state().comparison==='pattern'&&
    find('#verification .pattern-card.active'),'Matrix opens pattern comparison')
  const compared=state()
  if(compared.profile!==before.profile)throw Error('Profile changed during comparison')
  find('#back').click()
  await wait(()=>JSON.stringify(state())===JSON.stringify(before),'Back restores comparison state')
  find('#next').click()
  await wait(()=>JSON.stringify(state())===JSON.stringify(compared)&&find('#verification .pattern-card.active'),
    'Forward restores pattern comparison')
}catch(error){checks.push({check:error.message,passed:false})}
const snapshot=await (await fetch('/api/snapshot')).json()
await fetch('/__probe/result',{method:'POST',headers:{'Content-Type':'application/json'},
  body:JSON.stringify({checks,passed:checks.every(c=>c.passed),snapshotId:snapshot.snapshotId,
    viewport:[innerWidth,innerHeight]})})
