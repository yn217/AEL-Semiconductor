import {request as fetch} from '../../services/connection.mjs'
import {createRangeReader} from '../../services/range-reader.mjs'

export function setupFirstRequirement(snapshot,store){
  const panel=document.createElement('form')
  panel.innerHTML='<h3>最初の要求を登録</h3><p>仕様成果物と原文の行・列を指定してください。</p>'+
    '<label>仕様 <select name="artifact"></select></label>'+
    '<label>範囲 <input name="range" required placeholder="1:1-1:10" pattern="[0-9]+:[0-9]+-[0-9]+:[0-9]+"></label>'+
    '<button>原文を確認して要求化</button><p role="alert"></p>'
  document.querySelector('#spec').replaceChildren(panel)
  const select=panel.elements.artifact
  for(const file of store.destinationsFor(['spec']))
    if(file.profiles?.includes(snapshot.profileId))select.add(new Option(file.path,file.id))
  panel.onsubmit=async event=>{
    event.preventDefault()
    try{await openManualRequirement(snapshot,store.get(select.value),panel.elements.range.value)}
    catch(error){panel.querySelector('[role=alert]').textContent=error.message}
  }
  window.addEventListener('sael:draft-saved',()=>location.reload(),{once:true})
}

export async function openManualRequirement(snapshot,file,range){
  const match=/^(\d+):(\d+)-(\d+):(\d+)$/.exec(range)
  if(!match||file?.artifactKind!=='spec')throw Error('仕様原文の範囲を選択してください。')
  const [startLine,startColumn,endLine,endColumn]=match.slice(1).map(Number)
  const span={startLine,startColumn,endLine,endColumn}
  const controller=new AbortController()
  const read=createRangeReader(controller.signal)
  const quote=await read(file,span,snapshot.page)
  const dialog=document.createElement('dialog')
  dialog.id='manual-requirement-dialog'
  dialog.innerHTML=`<form>
    <header><strong>仕様から要求を草案登録</strong><button type="button" data-close>閉じる</button></header>
    <small data-location></small><pre data-quote></pre>
    <label>要求 ID <input name="id" required pattern="[A-Z][A-Z0-9_-]*" placeholder="REQ-"></label>
    <label>名称 <input name="title" required></label>
    <label>要求文 <textarea name="statement" required></textarea></label>
    <label>分類 <select name="scope"><option value="leaf">leaf</option><option value="composite">composite</option><option value="informative">informative</option></select></label>
    <label>親要求 ID <input name="parent"></label>
    <label>適用条件 <input name="condition" required></label>
    <fieldset data-acceptance><legend>受入条件</legend><div data-rows></div>
      <button type="button" data-add>条件を追加</button></fieldset>
    <label>登録理由 <textarea name="reason" required maxlength="2000"></textarea></label>
    <button type="button" data-preview>内容を確認</button>
    <pre data-preview-text hidden></pre>
    <label><input type="checkbox" data-confirm> 原文・要求・適用条件を確認した</label>
    <button type="submit" data-save disabled>未承認の草案を保存</button>
    <p role="alert" data-status></p>
  </form>`
  document.body.append(dialog)
  const find=s=>dialog.querySelector(s), form=find('form')
  find('[data-location]').textContent=file.path+' · '+range+' · '+file.hash.slice(0,12)
  find('[data-quote]').textContent=quote
  form.elements.statement.value=quote
  let serial=0, ready=false
  function invalidate(){
    ready=false
    find('[data-confirm]').checked=false
    find('[data-save]').disabled=true
    find('[data-preview-text]').hidden=true
  }
  function addRow(){
    const row=document.createElement('div')
    row.dataset.row=''
    row.innerHTML='<label>条件 ID <input data-id required></label>'+
      '<label>成立条件 <input data-condition required></label>'+
      '<label>期待結果 <input data-expected required></label>'+
      '<label>時点 <input data-timing required></label>'+
      '<label>観測信号（カンマ区切り） <input data-observables required></label>'+
      '<label>例外（カンマ区切り） <input data-exceptions></label>'+
      '<button type="button" data-remove>削除</button>'
    row.querySelector('[data-id]').value='AC-'+(++serial)
    row.querySelector('[data-remove]').onclick=()=>{row.remove();invalidate()}
    find('[data-rows]').append(row)
    invalidate()
  }
  addRow()
  find('[data-add]').onclick=addRow
  form.elements.scope.onchange=()=>{
    find('[data-acceptance]').hidden=form.elements.scope.value==='informative'
    find('[data-acceptance]').disabled=form.elements.scope.value==='informative'
    invalidate()
  }
  form.addEventListener('input',event=>{
    if(event.target!==find('[data-confirm]'))invalidate()
    else find('[data-save]').disabled=!ready||!event.target.checked
  })
  const list=s=>s.split(',').map(v=>v.trim()).filter(Boolean)
  function payload(){
    const f=form.elements
    const acceptance=f.scope.value==='informative'?[]:Array.from(dialog.querySelectorAll('[data-row]'),row=>{
      const v=k=>row.querySelector('[data-'+k+']').value.trim()
      return {id:v('id'),condition:v('condition'),expected:v('expected'),timing:v('timing'),
        observables:list(v('observables')),exceptions:list(v('exceptions'))}
    })
    return {expectedSnapshotId:snapshot.snapshotId,profileId:snapshot.profileId,
      artifactId:file.id,contentHash:file.hash,span,id:f.id.value.trim(),title:f.title.value.trim(),
      statement:f.statement.value.trim(),scope:f.scope.value,parent:f.parent.value.trim()||null,
      condition:f.condition.value.trim(),acceptance,reason:f.reason.value.trim()}
  }
  find('[data-preview]').onclick=()=>{
    if(!form.reportValidity())return
    const body=payload()
    if(body.scope==='leaf'&&!body.acceptance.length){
      find('[data-status]').textContent='leaf には受入条件が必要です。';return
    }
    find('[data-status]').textContent=''
    find('[data-preview-text]').textContent=JSON.stringify(body,null,2)
    find('[data-preview-text]').hidden=false
    ready=true
    find('[data-save]').disabled=!find('[data-confirm]').checked
  }
  form.onsubmit=async event=>{
    event.preventDefault()
    if(!ready||!find('[data-confirm]').checked)return
    find('[data-save]').disabled=true
    try{
      const response=await fetch('/api/v1/manual-requirements',{method:'POST',
        headers:{'Content-Type':'application/json','X-SAEL-Session':snapshot.session,'X-SAEL-Confirm':'yes'},
        body:JSON.stringify(payload())})
      if(!response.ok)throw Error(response.status===409?'版が変わりました。画面を再読み込みしてください。':'保存できませんでした。入力を確認してください。')
      find('[data-status]').textContent='草案を保存しました。新版を開いてください。'
      ready=false
      window.dispatchEvent(new Event('sael:draft-saved'))
    }catch(error){find('[data-status]').textContent=error.message;invalidate()}
  }
  find('[data-close]').onclick=()=>dialog.close()
  dialog.onclose=()=>{controller.abort();dialog.remove()}
  dialog.showModal()
}
