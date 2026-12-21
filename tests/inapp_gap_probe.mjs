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
  const snapshot=await (await fetch('/api/snapshot')).json()
  const headers={'Content-Type':'application/json','X-SAEL-Session':snapshot.session,'X-SAEL-Confirm':'yes'}
  const gapId=find(dialog+' [data-detail] strong').textContent.match(/GAP-[A-F0-9]{16}/)[0]
  const info=await (await fetch('/api/v1/gap-review?'+new URLSearchParams({snapshot:snapshot.snapshotId,gap:gapId}),
    {headers})).json()
  const caseId=info.gap.caseRefs[0], expectationId=info.gap.expectationRefs[0], anchorId=info.gap.sourceAnchorRefs[0]
  const ctx=await (await fetch('/api/v1/gap-drafts?'+new URLSearchParams({snapshot:snapshot.snapshotId,
    case:caseId,expectation:expectationId}),{headers})).json()
  const savedResponse=await fetch('/api/v1/gap-drafts',{method:'POST',headers,body:JSON.stringify({
    expectedSnapshotId:snapshot.snapshotId,profileId:snapshot.profileId,previewDigest:ctx.previewDigest,
    caseId,expectationId,anchorId,draftId:null,expectedRevision:0,requestId:crypto.randomUUID().replaceAll('-',''),
    replacement:ctx.anchors[anchorId].text+'（隔離試験）',reason:'隔離試験の修正案'})})
  if(!savedResponse.ok)throw Error('Local draft save failed')
  const draft=await savedResponse.json()
  const exported=await fetch('/api/v1/gap-drafts?'+new URLSearchParams({snapshot:snapshot.snapshotId,
    case:caseId,expectation:expectationId,draft:draft.draftId,export:String(draft.revision)}),{headers})
  const packet=await exported.json()
  if(!exported.ok||packet.status!=='draft'||packet.diffScope!=='anchor-snippet'||
    !packet.unifiedDiff.includes('隔離試験'))throw Error('Draft review export failed')
  checks.push({check:'Current draft review export',passed:true})
  ;[...document.querySelectorAll(dialog+' [data-detail] button')].find(b=>b.textContent==='次のレビュー操作').click()
  const draftForm=await wait(()=>find(dialog+' [data-detail] form'),'Draft link form')
  const draftAction=draftForm.querySelector('select');draftAction.value='draft_ready'
  draftAction.dispatchEvent(new Event('change'))
  draftForm.querySelector('input[required]').value='isolated reviewer'
  draftForm.querySelector('input[list]').value=draft.draftId+':'+draft.revision
  draftForm.querySelector('textarea').value='修正下書きを確認'
  for(const box of draftForm.querySelectorAll('input[type=checkbox]'))box.checked=true
  draftForm.querySelector('[type=submit]').click()
  await wait(()=>find(dialog+' [data-detail]')?.textContent.includes('draft_ready · 記録済み'),'Draft linked')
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
