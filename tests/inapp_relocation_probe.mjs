const checks=[]
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms))
const find=s=>document.querySelector(s)
async function wait(test,label){
  const end=performance.now()+45000
  while(performance.now()<end){if(test()){checks.push({check:label,passed:true});return}await pause(50)}
  throw Error(label)
}
try{
  try{await import('/app/app.js')}catch(error){throw Error('Workbench module: '+error.message+' '+(error.stack||'').slice(0,500))}
  await wait(()=>find('#jump option'),'Workbench ready')
  const jump=find('#jump')
  jump.value='REQ-FIFO-002'
  jump.dispatchEvent(new Event('change',{bubbles:true}))
  await wait(()=>find('#review-open'),'Review action available')
  find('#review-open').click()
  await wait(()=>find('#review-target option[value="TR-RTL-002"]'),'Trace available')
  const target=find('#review-target')
  target.value='TR-RTL-002'
  target.dispatchEvent(new Event('change',{bubbles:true}))
  const search=()=>[...document.querySelectorAll('#review-preview button')]
    .find(b=>b.textContent==='旧原文から一致範囲を探索')
  await wait(search,'Unresolved source offers relocation')
  search().click()
  await wait(()=>[...document.querySelectorAll('#review-preview button')]
    .some(b=>b.textContent.startsWith('候補 ')),'Exact text candidate displayed')
  const searches=[...document.querySelectorAll('#review-preview button')]
    .filter(b=>b.textContent==='旧原文から一致範囲を探索')
  for(const button of searches){
    if(button===search())continue
    button.click()
    await wait(()=>button.nextElementSibling?.textContent.includes('文字列一致の候補'),'Range search completed')
  }
  const uses=()=>[...document.querySelectorAll('#review-preview button')]
    .filter(b=>b.textContent==='この範囲を修正案に使用')
  const previewRefresh=()=>[...document.querySelectorAll('#review-preview button')]
    .filter(b=>b.textContent==='登録更新をプレビュー').at(-1)
  await wait(previewRefresh,'Artifact refresh offered')
  const reasonInput=previewRefresh().parentElement.querySelector('input')
  reasonInput.value='隔離原文の変更を確認'
  previewRefresh().click()
  try{await wait(()=>find('#review-preview')?.textContent.includes('ART-RTL.json · rev'),
    'Artifact refresh plan displayed')}catch(error){throw Error(error.message+': '+previewRefresh().nextElementSibling?.textContent)}
  const applyRefresh=[...document.querySelectorAll('#review-preview button')]
    .find(b=>b.textContent==='登録を更新して再読み込み')
  await wait(()=>applyRefresh?.disabled,'Refresh requires confirmation')
  await wait(()=>uses().length>=3,'RTL relocation choices available')
  const choices=uses()
  for(const button of choices.slice(0,3))button.click()
  await wait(()=>find('#review-spans')?.value.split('\n').filter(Boolean).length===3,
    'All RTL ranges transferred in order')
  find('#review-preview-button').click()
  await wait(()=>find('#review-preview')?.textContent.includes('追加予定'),'New trace draft previewed')
  const reason=find('#review-reason'), confirm=find('#review-confirm')
  reason.value='隔離 fixture の範囲を確認'
  reason.dispatchEvent(new Event('input',{bubbles:true}))
  confirm.checked=true
  confirm.dispatchEvent(new Event('change',{bubbles:true}))
  await wait(()=>find('#review-save').disabled&&find('#review-preview').textContent.includes('contentHash'),
    'Stale artifact blocks draft save')
  const theme=find('#theme'), light=document.body.classList.contains('light')
  theme.click()
  await wait(()=>document.body.classList.contains('light')!==light,'Alternate theme displayed')
  theme.click()
  await wait(()=>document.body.classList.contains('light')===light,'Original theme restored')
}catch(error){checks.push({check:error.message,passed:false})}
const snapshot=await (await fetch('/api/snapshot')).json()
await fetch('/__probe/result',{method:'POST',headers:{'Content-Type':'application/json'},
  body:JSON.stringify({checks,passed:checks.every(c=>c.passed),viewport:[innerWidth,innerHeight],snapshotId:snapshot.snapshotId})})
