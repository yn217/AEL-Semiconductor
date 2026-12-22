// AT-005: the server removes one link only from its temporary fixture copy.
const checks=[]
const find=selector=>document.querySelector(selector)
async function waitFor(test,label){
  const deadline=performance.now()+20000
  while(performance.now()<deadline){
    const value=test()
    if(value)return value
    await new Promise(done=>setTimeout(done,50))
  }
  throw Error('Timeout: '+label)
}
function check(value,label){checks.push({check:label,passed:!!value});if(!value)throw Error(label)}
try{
  await waitFor(()=>find('#jump option[value="REQ-FIFO-003-A"]'),'requirements')
  const select=find('#jump');select.value='REQ-FIFO-003-A';select.dispatchEvent(new Event('change',{bubbles:true}))
  const kind=find('#right-kind');kind.value='pattern';kind.dispatchEvent(new Event('change',{bubbles:true}))
  const pattern=await waitFor(()=>find('#verification [data-id="VP-FIFO-003-03"]'),'pattern')
  pattern.click()
  const checkpoint=await waitFor(()=>find('#verification .pattern-card.active [data-checkpoint="CP-04"]'),'checkpoint')
  checkpoint.click()
  const observed=await waitFor(()=>find('#verification [data-observed-checkpoint="CP-04"]'),'observations')
  check(select.value==='REQ-FIFO-003-A','Requirement retained')
  check(observed.textContent.includes('SVA/Checkerリンクなし'),'Missing checker explicitly labelled')
  check(![...observed.querySelectorAll('[data-id]')].some(b=>/SVA|Checker/.test(b.textContent)),
    'No fabricated checker link')
  check(!!observed.querySelector('[data-id]'),'Test observation remains available')
  check(!!find('#verification [data-observed-checkpoint="CP-03"] [data-id]'),'Other checkpoint retains its link')
}catch(error){if(checks.at(-1)?.passed!==false)checks.push({check:error.message,passed:false})}
let snapshotId=null
try{snapshotId=(await (await fetch('/api/snapshot')).json()).snapshotId}catch{}
const result={scope:'AT-005 missing observation in isolated fixture',checks,
  passed:checks.length===5&&checks.every(c=>c.passed),viewport:[innerWidth,innerHeight],snapshotId}
await fetch('/__probe/result',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(result)})
