// Snapshot diagnostics are fetched a page at a time from the read-only API.
export function setupDiagnostics(button,{request,snapshot,canOpen,open}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview'
  dialog.setAttribute('aria-label','索引・契約診断')
  dialog.innerHTML='<header><strong>索引・契約診断</strong><button data-close>閉じる</button></header>'+
    '<p>現在のスナップショットに対する診断です。原文は変更しません。</p>'+
    '<label>重大度 <select data-severity><option value="">すべて</option>'+
    '<option value="error">エラー</option><option value="warning">警告</option></select></label>'+
    '<p role="status" data-status></p><div class="decision-scroll"><table><thead><tr>'+
    '<th>規則</th><th>重大度</th><th>対象</th><th>内容</th></tr></thead><tbody></tbody></table></div>'+
    '<nav><button data-prev>前へ</button><span data-page></span><button data-next>次へ</button></nav>'
  document.body.append(dialog)
  const $=selector=>dialog.querySelector(selector)
  let active=null,cursors=[null],index=0,next=null
  async function page(){
    active?.abort()
    const controller=active=new AbortController()
    const status=$('[data-status]'),body=$('tbody')
    body.replaceChildren()
    next=null
    $('[data-prev]').disabled=index===0
    $('[data-next]').disabled=true
    $('[data-page]').textContent=(index+1)+' ページ'
    status.textContent='診断を取得中…'
    const query=new URLSearchParams({profile:snapshot.profileId,snapshot:snapshot.snapshotId,limit:'100'})
    if($('[data-severity]').value)query.set('severity',$('[data-severity]').value)
    if(cursors[index])query.set('cursor',cursors[index])
    try{
      const response=await request('/api/v1/diagnostics?'+query,{
        signal:controller.signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      const result=await response.json()
      if(!response.ok)throw Error(result.message||'診断を取得できません。')
      if(controller.signal.aborted)return
      if(result.snapshotId!==snapshot.snapshotId||result.profileId!==snapshot.profileId)
        throw Error('版が変わりました。画面を再読み込みしてください。')
      if(!Array.isArray(result.data))throw Error('診断の応答を確認できません。')
      next=result.nextCursor
      status.textContent=result.data.length+' 件を表示中'+(result.data.length?'':' · 該当なし')
      for(const diagnostic of result.data){
        const row=document.createElement('tr')
        for(const value of [diagnostic.ruleId,diagnostic.severity]){
          const cell=document.createElement('td');cell.textContent=value||'—';row.append(cell)
        }
        const target=document.createElement('td'),id=diagnostic.entityId
        if(id&&canOpen(id)){
          const jump=document.createElement('button');jump.textContent=id
          jump.onclick=async()=>{
            try{await open(id);dialog.close()}
            catch(error){status.textContent=error.message}
          }
          target.append(jump)
        }else target.textContent=id||'—'
        const message=document.createElement('td');message.textContent=diagnostic.message||'—'
        if(Array.isArray(diagnostic.sourcePaths))for(const path of diagnostic.sourcePaths){
          const source=document.createElement('div');source.textContent=path;message.append(source)
        }
        row.append(target,message);body.append(row)
      }
      $('[data-next]').disabled=!next
    }catch(error){
      if(!controller.signal.aborted)status.textContent=error.message
    }
  }
  function reset(){cursors=[null];index=0;page()}
  $('[data-severity]').onchange=reset
  $('[data-close]').onclick=()=>dialog.close()
  $('[data-prev]').onclick=()=>{if(index>0){index--;page()}}
  $('[data-next]').onclick=()=>{if(next){cursors[index+1]=next;index++;page()}}
  dialog.onclose=()=>{active?.abort();active=null}
  button.onclick=()=>{dialog.showModal();reset()}
}
