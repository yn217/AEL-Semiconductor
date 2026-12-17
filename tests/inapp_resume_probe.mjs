// Opt-in, multi-navigation browser test of the real resume button.
const stageKey='sael.probe.resume.stage'
const checks=[]
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms))
async function waitFor(test,label){
  const end=performance.now()+30000
  while(performance.now()<end){if(test())return;await pause(50)}
  throw Error('Timeout: '+label)
}
function check(ok,label){checks.push({check:label,passed:!!ok});if(!ok)throw Error(label)}
const find=s=>document.querySelector(s)
function visible(){
  const pane=find('#spec'), top=pane.getBoundingClientRect().top
  const row=[...pane.querySelectorAll('[data-source-line]')].find(e=>e.getBoundingClientRect().bottom>top+1)
  return row?{line:Number(row.dataset.sourceLine),offset:row.getBoundingClientRect().top-top}:null
}
try{
  await waitFor(()=>find('#spec .raw')||find('#spec article'),'specification')
  const stage=JSON.parse(sessionStorage.getItem(stageKey)||'null')
  if(!stage){
    if(find('#source').textContent!=='原文')find('#source').click()
    await waitFor(()=>find('#spec [data-id=REQ-FIFO-003-A]'),'requirement')
    find('#spec [data-id=REQ-FIFO-003-A]').click()
    if(find('#source').textContent==='原文')find('#source').click()
    await waitFor(()=>find('#spec [data-source-line]'),'source rows')
    if(new URLSearchParams(location.search).has('long')){
      await waitFor(()=>find('#spec .paging input'),'source window navigation')
      const input=find('#spec .paging input');input.value='1500';input.form.requestSubmit()
      await waitFor(()=>find('#spec [data-source-line="1500"]'),'deep source window')
      find('#spec').scrollTop+=90
    }else find('#spec').scrollTop=150
    await pause(700)
    const position=visible()
    check(position&&find('#spec').scrollTop>0,'Source scrolled')
    sessionStorage.setItem(stageKey,JSON.stringify(position))
    location.replace('/?resumeProbe=1'+(new URLSearchParams(location.search).has('long')?'&long=1':''))
  }else if(!stage.resuming){
    await waitFor(()=>!find('[data-resume]').hidden,'resume button')
    sessionStorage.setItem(stageKey,JSON.stringify({...stage,resuming:true}))
    find('[data-resume]').click()
  }else if(stage.resuming){
    await waitFor(()=>find('#jump')?.value==='REQ-FIFO-003-A'&&visible()?.line===stage.line,'restored source line')
    await pause(500)
    const actual=visible()
    check(actual?.line===stage.line,`Restored source line ${stage.line} actual ${actual?.line}`)
    if(new URLSearchParams(location.search).has('long'))check(stage.line>1000,'Restored deep source window')
    check(Math.abs(actual.offset-stage.offset)<5,'Restored source offset')
    check(find('#jump').value==='REQ-FIFO-003-A','Restored requirement')
    sessionStorage.removeItem(stageKey)
    await report(true)
  }else throw Error('Unexpected resume stage')
}catch(error){
  const stage=sessionStorage.getItem(stageKey)
  const key=Object.keys(localStorage).find(k=>k.startsWith('sael.last-work:'))
  let saved
  try{saved=JSON.parse(localStorage.getItem(key))?.panes?.spec}catch{}
  checks.push({check:'Debug '+JSON.stringify({stage:stage?JSON.parse(stage):null,
    visible:visible(),saved,jump:find('#jump')?.value,errors:window.__probeErrors,
    notice:find('#notice')?.textContent,debug:window.__resumeDebug}).slice(0,3000),passed:false})
  sessionStorage.removeItem(stageKey)
  checks.push({check:error.message,passed:false})
  await report(false)
}
async function report(passed){
  const snapshot=await (await fetch('/api/snapshot')).json()
  await fetch('/__probe/result',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({checks,passed,viewport:[innerWidth,innerHeight],snapshotId:snapshot.snapshotId})})
}
