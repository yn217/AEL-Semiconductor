// AT-018: two submissions against one snapshot in an isolated review sandbox.
const checks=[], find=s=>document.querySelector(s)
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms))
async function wait(test,label){
  const until=performance.now()+30000
  while(performance.now()<until){if(test()){checks.push({check:label,passed:true});return}await pause(25)}
  throw Error(label)
}
const original=window.fetch.bind(window), statuses=[]
try{
  await import('/app/app.js')
  await wait(()=>find('#jump')?.options.length>1,'Requirements loaded')
  const jump=find('#jump')
  jump.value='REQ-FIFO-003-A';jump.dispatchEvent(new Event('change',{bubbles:true}))
  await wait(()=>!find('#review-open')?.disabled,'Review available')
  find('#review-open').click()
  await wait(()=>find('#review-target option[value="TR-RTL-003-A"]'),'Trace loaded')
  const target=find('#review-target')
  target.value='TR-RTL-003-A';target.dispatchEvent(new Event('change',{bubbles:true}))
  await wait(()=>find('#review-preview')?.textContent.includes('wr_accept'),'Trace preview loaded')
  const reason=find('#review-reason'), confirm=find('#review-confirm')
  reason.value='隔離環境で版競合を確認';reason.dispatchEvent(new Event('input',{bubbles:true}))
  confirm.checked=true;confirm.dispatchEvent(new Event('change',{bubbles:true}))
  window.fetch=async(input,init)=>{
    if(input!=='/api/v1/reviews'||init?.method!=='POST')return original(input,init)
    const first=await original(input,init);statuses.push(first.status)
    if(!first.ok)return first
    const second=await original(input,init);statuses.push(second.status)
    return second
  }
  await wait(()=>!find('#review-approve')?.disabled,'Approval enabled')
  find('#review-approve').click()
  await wait(()=>find('#review-status')?.textContent.includes('409'),'Conflict displayed')
  if(statuses[0]!==200||statuses[1]!==409||!find('#review-approve').disabled||
      !find('#review-status').textContent.includes('版競合'))throw Error('Conflict did not block overwrite')
  checks.push({check:'First write accepted, stale write rejected and approval disabled',passed:true})
}catch(error){checks.push({check:error.message,passed:false})}
finally{window.fetch=original}
const snapshot=await (await original('/api/snapshot')).json()
await original('/__probe/result',{method:'POST',headers:{'Content-Type':'application/json'},
  body:JSON.stringify({checks,statuses,passed:checks.every(c=>c.passed),snapshotId:snapshot.snapshotId,
    viewport:[innerWidth,innerHeight]})})
