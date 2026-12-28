export function setupGuiReleaseWorkbench(button,{request,snapshot}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview'
  dialog.setAttribute('aria-label','GUI 受入・移行')
  dialog.style.cssText='width:min(850px,94vw);max-height:90vh;overflow:auto'
  dialog.innerHTML='<header><strong>GUI 受入・移行</strong> <button data-close>閉じる</button></header>'+
    '<p data-context></p><p>評価結果は独立レビュー待ちとして記録します。復元は隔離先に配置します。</p>'+
    '<label>評価 manifest のプロジェクト相対 JSON パス <input data-manifest></label> '+
    '<button data-preview>Gate 評価</button> <button data-save disabled>評価記録を保存</button>'+
    '<hr><label>バックアップ対象 .sael/coverage/*.sqlite3（改行区切り）'+
    '<textarea data-paths rows="3"></textarea></label> '+
    '<button data-backup-preview>バックアップを確認</button> <button data-backup disabled>バックアップ作成</button>'+
    '<hr><label>バックアップ ID <input data-id></label> '+
    '<button data-restore-preview>復元内容を確認</button> <button data-restore disabled>隔離先へ復元</button>'+
    '<hr><label>操作理由 <input data-reason maxlength="1024"></label> '+
    '<button data-history>記録一覧</button><select data-reports aria-label="評価記録"></select> '+
    '<button data-report disabled>記録を表示</button><p data-status role="status"></p>'+
    '<pre data-result style="white-space:pre-wrap;overflow-wrap:anywhere;max-height:40vh;overflow:auto"></pre>'
  document.body.append(dialog)
  const q=name=>dialog.querySelector('[data-'+name+']')
  q('context').textContent=[snapshot.projectId,snapshot.profileId,snapshot.snapshotId].join(' · ')
  let revision=0, busy=false, prepared=null
  const show=value=>{q('result').textContent=JSON.stringify(value,null,2)}
  function invalidate(){
    revision++;prepared=null
    for(const name of ['save','backup','restore'])q(name).disabled=true
  }
  for(const name of ['manifest','paths','id','reason'])q(name).addEventListener('input',invalidate)
  async function call(operation,payload={}){
    const response=await request('/api/v1/gui-release-workbench',{method:'POST',headers:{
      'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
      body:JSON.stringify({snapshot:snapshot.snapshotId,profile:snapshot.profileId,operation,payload,
        reason:q('reason').value.trim()})})
    const data=await response.json()
    if(!response.ok)throw Error(data.error||'操作を完了できません')
    return data
  }
  function bind(name,fn){
    q(name).onclick=async()=>{
      if(busy)return
      busy=true;const stamp=revision
      q('status').textContent='処理中…'
      try{await fn(stamp)}
      catch(error){q('status').textContent=error.message}
      finally{busy=false}
    }
  }
  function prepare(kind,payload,result,stamp,buttonName){
    if(stamp!==revision)return
    invalidate();prepared={kind,payload,token:result.previewDigest}
    q(buttonName).disabled=false;show(result);q('status').textContent='内容を確認してください'
  }
  function paths(){return q('paths').value.split(/\r?\n/).map(s=>s.trim()).filter(Boolean)}
  bind('preview',async stamp=>{
    const payload={manifestPath:q('manifest').value.trim()}
    prepare('gate',payload,await call('gate-preview',payload),stamp,'save')
  })
  bind('backup-preview',async stamp=>{
    const payload={paths:paths()}
    prepare('backup',payload,await call('backup-preview',payload),stamp,'backup')
  })
  bind('restore-preview',async stamp=>{
    const payload={backupId:q('id').value.trim()}
    prepare('restore',payload,await call('restore-preview',payload),stamp,'restore')
  })
  for(const [name,kind,operation] of [['save','gate','gate-save'],['backup','backup','backup-create'],
    ['restore','restore','restore-stage']]){
    bind(name,async()=>{
      if(prepared?.kind!==kind)throw Error('再度プレビューしてください')
      const {payload,token}=prepared
      invalidate()
      const result=await call(operation,{...payload,previewDigest:token})
      show(result);q('status').textContent='記録しました。原本は変更していません。'
    })
  }
  bind('history',async()=>{
    const data=await call('history')
    q('reports').replaceChildren()
    for(const report of data.reports){
      const option=document.createElement('option')
      option.value=report.id;option.textContent=report.id.slice(0,12)+' · '+report.reason
      q('reports').append(option)
    }
    q('report').disabled=!data.reports.length;show(data);q('status').textContent='記録一覧'
  })
  bind('report',async()=>{show(await call('report',{reportId:q('reports').value}));q('status').textContent='記録を表示しました'})
  q('close').onclick=()=>dialog.close()
  button.onclick=()=>dialog.showModal()
}
