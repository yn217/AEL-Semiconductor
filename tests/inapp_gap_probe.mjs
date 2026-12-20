// Isolated manual gap review in the opt-in review sandbox.
const checks=[]
const wait=async (test,label)=>{
  const end=performance.now()+60000
  while(performance.now()<end){
    const value=test()
    if(value){checks.push({check:label,passed:true});return value}
    await new Promise(resolve=>setTimeout(resolve,100))
  }
  throw Error(label+' · '+(find('#notice')?.textContent||'')+' · '+(find('#status')?.textContent||'')+
    ' · '+(find('#interaction-preview-open')?.outerHTML||'missing'))
}
const find=s=>document.querySelector(s)
try{
  const open=await wait(()=>find('#interaction-preview-open:not([hidden])'),'Interaction tool available')
  open.click()
  const dialog='dialog.interaction-preview'
  const group=await wait(()=>[...document.querySelectorAll(dialog+' [data-gap-group]')]
    .find(b=>Number(b.textContent.match(/\d+/)?.[0])>0),'Gap group available')
  group.click()
  const review=await wait(()=>[...document.querySelectorAll(dialog+' [data-gaplist] button')]
    .find(b=>b.textContent==='手動レビュー'),'Gap review available')
  review.click()
  const form=await wait(()=>find(dialog+' [data-detail] form'),'Manual review form')
  form.querySelector('input[required]').value='isolated reviewer'
  form.querySelector('textarea').value='隔離試験で根拠を確認'
  for(const box of form.querySelectorAll('input[type=checkbox]'))box.checked=true
  form.querySelector('[type=submit]').click()
  await wait(()=>find(dialog+' [data-detail]')?.textContent.includes('記録済み'),'Review recorded')
  const next=await wait(()=>[...document.querySelectorAll(dialog+' [data-detail] button')]
    .find(b=>b.textContent==='次のレビュー操作'),'Follow-up action available')
  const fix=await fetch('/__probe/gap-fix',{method:'POST',headers:{'X-SAEL-Confirm':'yes'}})
  if(!fix.ok)throw Error('Isolated fixture update failed')
  next.click()
  const follow=await wait(()=>find(dialog+' [data-detail] form'),'Follow-up form')
  const decision=follow.querySelector('select')
  decision.value='recheck';decision.dispatchEvent(new Event('change'))
  if(!find(dialog+' [data-detail]')?.textContent.includes('対象診断を検出しませんでした'))throw Error('Diagnostic not cleared')
  follow.querySelector('input[required]').value='isolated reviewer'
  follow.querySelector('textarea').value='現行版の診断を再確認'
  for(const box of follow.querySelectorAll('input[type=checkbox]'))box.checked=true
  follow.querySelector('[type=submit]').click()
  await wait(()=>find(dialog+' [data-detail]')?.textContent.includes('recheck · 記録済み'),'Recheck recorded')
  ;[...document.querySelectorAll(dialog+' [data-detail] button')].find(b=>b.textContent==='次のレビュー操作').click()
  const resolution=await wait(()=>find(dialog+' [data-detail] form'),'Resolution form')
  resolution.querySelector('select').value='resolve'
  resolution.querySelector('input[required]').value='isolated reviewer'
  resolution.querySelector('textarea').value='診断解消を確認'
  for(const box of resolution.querySelectorAll('input[type=checkbox]'))box.checked=true
  resolution.querySelector('[type=submit]').click()
  await wait(()=>find(dialog+' [data-detail]')?.textContent.includes('resolved · 記録済み'),'Resolution recorded')
  find(dialog+' [data-close]').click()
}catch(error){checks.push({check:error.message,passed:false})}
const snapshot=await (await fetch('/api/snapshot')).json()
const result={checks,passed:checks.every(c=>c.passed),viewport:[innerWidth,innerHeight],snapshotId:snapshot.snapshotId}
await fetch('/__probe/result',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(result)})
