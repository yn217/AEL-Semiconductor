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
  review.parentElement.querySelector('button').click()
  const cells=await wait(()=>[...document.querySelectorAll(dialog+' .timing-grid button')].length&&
    [...document.querySelectorAll(dialog+' .timing-grid button')],'Timeline cells')
  let edit
  for(const cell of cells){
    cell.click()
    edit=[...document.querySelectorAll(dialog+' [data-detail] button')].find(b=>b.textContent.includes('修正案を編集'))
    if(edit)break
  }
  if(!edit)throw Error('Draft editor unavailable')
  edit.click()
  const editor=await wait(()=>find(dialog+' [data-detail] form textarea')?.closest('form'),'Draft editor')
  const fields=editor.querySelectorAll('textarea')
  fields[0].value+='（画面出力試験）';fields[0].dispatchEvent(new Event('input',{bubbles:true}))
  fields[1].value='隔離したレビュー出力試験';fields[1].dispatchEvent(new Event('input',{bubbles:true}))
  editor.querySelector('[type=submit]').click()
  await wait(()=>editor.textContent.includes('を保存しました'),'Draft saved in UI')
  const exportButton=[...editor.querySelectorAll('button')].find(b=>b.textContent.includes('レビュー用に出力'))
  if(!exportButton||exportButton.disabled)throw Error('Export button unavailable')
  let blob,filename
  const createUrl=URL.createObjectURL.bind(URL), clickLink=HTMLAnchorElement.prototype.click
  URL.createObjectURL=value=>{blob=value;return createUrl(value)}
  HTMLAnchorElement.prototype.click=function(){filename=this.download}
  try{
    exportButton.click()
    await wait(()=>editor.textContent.includes('レビュー用差分を出力しました'),'Review exported in UI')
    const packet=JSON.parse(await blob.text())
    if(!filename?.endsWith('-review.json')||!packet.unifiedDiff.includes('画面出力試験')||
      packet.impact?.basis!=='shared-source-anchor'||packet.impact.executed!=='not_assessed')throw Error('Invalid review download')
    const add=[...editor.querySelectorAll('button')].find(b=>b.textContent==='一括レビューに追加')
    if(!add||add.disabled)throw Error('Bundle add unavailable')
    add.click()
    const bundle=find(dialog+' [data-bundle-export]');bundle.click()
    await wait(()=>find(dialog+' [data-bundle-status]')?.textContent.includes('レビュー束を出力しました'),'Bundle exported in UI')
    const group=JSON.parse(await blob.text())
    if(filename!=='gap-review-bundle.json'||group.format!=='sael-gap-review-bundle-v1'||group.packets.length!==1||
      !group.packets[0].unifiedDiff.includes('画面出力試験'))throw Error('Invalid bundle download')
  }finally{URL.createObjectURL=createUrl;HTMLAnchorElement.prototype.click=clickLink}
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
