import {request as fetch} from './connection.mjs'
import {setInlineFeedback} from '../components/inline-feedback.mjs'
// The server is bound to the project selected at launch. Expose its context
// without accepting arbitrary filesystem paths from the browser.
export function setupProjectSettings(snapshot,migration){
  const dialog=document.createElement('dialog')
  dialog.setAttribute('aria-label','プロジェクトと表示設定')
  dialog.innerHTML=`<header><strong>プロジェクトと表示設定</strong><button data-close>閉じる</button></header>
    <dl><dt>プロジェクト</dt><dd data-project></dd><dt>プロファイル</dt><dd data-profile></dd>
    <dt>トップモジュール</dt><dd data-tops></dd><dt>スナップショット</dt><dd data-snapshot></dd>
    <dt>索引状態</dt><dd data-status role="status"></dd></dl>
    <fieldset><legend>表示設定</legend><button data-theme>テーマを切り替える</button>
    <label>仕様ペイン幅 <input data-width type="range" min="0" max="100"></label></fieldset>
    <fieldset data-migration hidden><legend>作業ナビの表示</legend>
    <label>表示方式 <select data-migration-mode><option value="standard">標準比較</option>
    <option value="guided">作業ナビを表示</option></select></label>
    <p>切替はこのブラウザのプロジェクト・プロファイル別設定です。標準比較でも既存の操作を利用できます。</p>
    <button data-rollback-mode>前の表示方式に戻す</button>
    <details><summary>表示方式の切替履歴</summary><ol data-mode-history></ol></details>
    <div data-mode-preview hidden><p data-mode-description></p><button data-mode-apply>変更を適用</button><button data-mode-cancel>取消</button></div>
    <button data-apply-stored-mode hidden>別タブの表示設定を適用</button>
    <p data-migration-status role="status"></p></fieldset>
    <button data-import>仕様書を追加</button> <button data-rtl-import>RTL原文を登録</button> <button data-profile-sources>解析順にRTLを追加</button>
    <fieldset><legend>登録済みプロジェクト</legend>
      <select data-projects aria-label="開くプロジェクト"></select>
      <select data-project-profile aria-label="開くプロファイル" disabled></select>
      <button data-open-project disabled>選択したプロジェクトを開く</button>
      <p data-project-status role="status"></p>
    </fieldset><p>追加のプロジェクトは起動時に --project-to-open で登録できます。</p>`
  document.body.append(dialog)
  const find=s=>dialog.querySelector(s)
  let refreshMigration=()=>{}
  if(migration){
    find('[data-migration]').hidden=false
    const mode=find('[data-migration-mode]'), status=find('[data-migration-status]')
    const applyStored=find('[data-apply-stored-mode]')
    let notified=false,plan=null
    const preview=find('[data-mode-preview]'), rollback=find('[data-rollback-mode]')
    const clear=()=>{plan=null;preview.hidden=true;mode.value=migration.getMode()}
    const refreshStored=()=>{
      const list=find('[data-mode-history]')
      list.replaceChildren(...migration.history().slice().reverse().map(item=>{
        const row=document.createElement('li')
        row.textContent=item.at+' · '+(item.action==='rollback'?'復元':'切替')+' · '+item.from+' → '+item.to
        return row
      }))
      if(!list.children.length){
        const row=document.createElement('li');row.textContent='記録なし';list.append(row)
      }
      const pending=migration.getStoredMode()!==migration.getMode()
      mode.value=migration.getMode()
      applyStored.hidden=!pending
      rollback.disabled=pending||!migration.preview(null,true)
      if(pending){clear();setInlineFeedback(status,'warning','別タブで表示設定が変更されました。適用するまで現在の画面を維持します。')}
      else if(notified)status.textContent=''
      notified=pending
    }
    refreshMigration=refreshStored
    window.addEventListener('storage',event=>{
      if(event.key===migration.storageKey||event.key===null){clear();refreshStored()}
    })
    applyStored.onclick=()=>{clear();migration.applyStored();refreshStored()
      setInlineFeedback(status,'success','別タブの表示設定を適用しました。')}
    function showPlan(next){
      plan=next;mode.value=migration.getMode()
      if(!plan){preview.hidden=true;setInlineFeedback(status,'warning','変更できる表示履歴がありません。');return}
      find('[data-mode-description]').textContent=plan.from+' → '+plan.to+
        '。作業ナビの表示を変更します。仕様、判断、編集中の内容は保持します。'
      preview.hidden=false
    }
    mode.onchange=()=>showPlan(migration.preview(mode.value))
    rollback.onclick=()=>showPlan(migration.preview(null,true))
    find('[data-mode-cancel]').onclick=clear
    find('[data-mode-apply]').onclick=()=>{
      const ok=!!plan&&migration.apply(plan)
      clear();refreshStored()
      setInlineFeedback(status,ok?'success':'warning',ok?'表示方式を変更しました。':'設定が変わりました。再確認してください。')
    }
    refreshStored()
  }
  find('[data-project]').textContent=(snapshot.projectTitle||snapshot.projectId)+' · '+snapshot.projectId
  find('[data-profile]').textContent=snapshot.profileId||'default'
  find('[data-tops]').textContent=(snapshot.profile?.topModules||[]).join(', ')||'未指定'
  find('[data-snapshot]').textContent=snapshot.snapshotId||'未取得'
  const splitter=document.querySelector('#workspace > input'), width=find('[data-width]')
  find('[data-width]').oninput=()=>{
    splitter.value=width.value
    splitter.dispatchEvent(new Event('input'))
    width.value=splitter.value
  }
  find('[data-theme]').onclick=()=>document.getElementById('theme').click()
  find('[data-close]').onclick=()=>dialog.close()
  find('[data-profile-sources]').onclick=()=>openProfileSources(snapshot)
  find('[data-rtl-import]').onclick=()=>{
    if(!snapshot.session)return
    dialog.close();openRtlImport(snapshot)
  }
  find('[data-import]').onclick=()=>{
    dialog.close()
    openSpecImport(snapshot)
  }
  async function projectRequest(body,signal){
    const response=await fetch('/api/v1/projects',{method:'POST',signal,headers:{
      'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'
    },body:JSON.stringify(body)})
    const data=await response.json()
    if(!response.ok)throw Error(data.message||'プロジェクトを開けません。')
    return data.data
  }
  const projects=find('[data-projects]'), profile=find('[data-project-profile]')
  const open=find('[data-open-project]'), projectStatus=find('[data-project-status]')
  let catalog=new Map(), dialogRequest=null
  dialog.addEventListener('close',()=>{
    if(!dialog.open){dialogRequest?.abort();dialogRequest=null}
  })
  projects.onchange=()=>{
    const item=catalog.get(projects.value)
    profile.replaceChildren()
    for(const id of item?.profiles||[])profile.add(new Option(id,id))
    if(item)profile.value=item.id===currentProjectId&&item.profiles.includes(snapshot.profileId)
      ?snapshot.profileId:item.defaultProfile
    profile.disabled=!item
    open.disabled=!item||!profile.value
  }
  let currentProjectId=null
  open.onclick=async()=>{
    if(!projects.value)return
    const request=dialogRequest
    const live=()=>dialog.open&&dialogRequest===request&&!request.signal.aborted
    open.disabled=true;projectStatus.textContent='プロジェクトを準備中…'
    try{
      const {url}=await projectRequest({action:'open',projectId:projects.value,profileId:profile.value},request.signal)
      if(!live())return
      const target=new URL(url)
      if(target.protocol!=='http:'||target.hostname!=='127.0.0.1'||target.pathname!=='/'||target.search||target.hash)
        throw Error('接続先を確認できません。')
      location.assign(target.href)
    }catch(error){if(live()){projectStatus.textContent=error.message;open.disabled=false}}
  }
  document.getElementById('project-open').onclick=async()=>{
    refreshMigration()
    dialogRequest?.abort()
    const request=dialogRequest=new AbortController()
    const live=()=>dialog.open&&dialogRequest===request&&!request.signal.aborted
    width.value=splitter.value
    find('[data-status]').textContent='確認中…'
    dialog.showModal()
    projects.replaceChildren(new Option('選択してください',''))
    projects.disabled=true;catalog.clear();currentProjectId=null
    profile.replaceChildren();profile.disabled=true;open.disabled=true
    projectStatus.textContent='登録を確認中…'
    projectRequest({action:'list'},request.signal).then(data=>{
      if(!live())return
      catalog=new Map(data.projects.map(item=>[item.id,item]))
      currentProjectId=data.currentProjectId
      for(const item of data.projects){
        const option=new Option(item.path+(item.available?'':' · 利用不可'),item.id)
        option.disabled=!item.available;projects.add(option)
      }
      projects.disabled=false
      projectStatus.textContent=''
    }).catch(error=>{if(live())projectStatus.textContent=error.message})
    try{
      const response=await fetch('/api/status',{signal:request.signal})
      if(!response.ok)throw Error('status')
      const state=await response.json()
      if(!live())return
      find('[data-status]').textContent=state.problem?'更新失敗 · 現行版を保持':state.indexing?'索引更新中':
        state.snapshotId===snapshot.snapshotId?'現行版':'新版あり'
    }catch{if(live())find('[data-status]').textContent='接続できません'}
  }
}

function openSpecImport(snapshot){
  const dialog=document.createElement('dialog')
  dialog.setAttribute('aria-label','仕様書の取り込み')
  dialog.innerHTML=`<form><header><strong>仕様書の取り込み</strong><button type="button" data-close>閉じる</button></header>
    <p>設定済み仕様ルート内の Markdown を指定します。REQ-ID 見出しと次の段落を草案にします。</p>
    <label>プロジェクト相対パス（1行に1件）<textarea data-files required rows="4" placeholder="specs/interface.md"></textarea></label>
    <button data-preview>プレビュー</button><div data-results></div>
    <label><input type="checkbox" data-confirm disabled> 保存する草案と変更対象を確認した</label>
    <button type="button" data-save disabled>草案を保存</button><p role="status" data-status></p></form>`
  document.body.append(dialog)
  const find=s=>dialog.querySelector(s), files=find('[data-files]'), confirm=find('[data-confirm]')
  const save=find('[data-save]'), status=find('[data-status]'), results=find('[data-results]')
  let preview=null, generation=0
  function invalidate(){
    generation++;preview=null;confirm.checked=false;confirm.disabled=true;save.disabled=true
    results.replaceChildren()
  }
  async function send(body){
    const response=await fetch('/api/v1/spec-import',{method:'POST',headers:{
      'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'
    },body:JSON.stringify(body)})
    const data=await response.json()
    if(!response.ok)throw Error(data.message||'取り込めません。')
    return data.data
  }
  files.oninput=invalidate
  find('[data-close]').onclick=()=>dialog.close()
  dialog.onclose=()=>{generation++;dialog.remove()}
  find('form').onsubmit=async event=>{
    event.preventDefault();invalidate()
    const ticket=generation, paths=files.value.split(/\r?\n/).map(s=>s.trim()).filter(Boolean)
    status.textContent='確認中…'
    try{
      const data=await send({snapshotId:snapshot.snapshotId,files:paths})
      if(ticket!==generation)return
      const list=document.createElement('ul')
      for(const entry of data.entries){
        const li=document.createElement('li')
        li.textContent=entry.id+' · '+entry.path+':'+entry.first+' · '+
          ({new:'新規草案',unchanged:'一致',changed:'変更あり・既存要求を保持',conflict:'競合'}[entry.state]||entry.state)+
          (entry.rangeCount>1?' · 原文範囲 '+entry.rangeCount+' 件':'')
        list.append(li)
      }
      results.append(list)
      for(const problem of data.problems){
        const p=document.createElement('p');p.textContent=problem;results.append(p)
      }
      const planned=document.createElement('p')
      planned.textContent='追加ファイル: '+(data.planned.join(', ')||'なし')
      results.append(planned)
      status.textContent=data.problems.length?'競合を解消してください。':'プレビュー完了'
      if(!data.problems.length&&data.planned.length){
        preview={paths,digest:data.planDigest};confirm.disabled=false
      }
    }catch(error){if(ticket===generation)status.textContent=error.message}
  }
  confirm.onchange=()=>save.disabled=!preview||!confirm.checked
  save.onclick=async()=>{
    if(!preview||!confirm.checked)return
    save.disabled=true;status.textContent='保存中…'
    try{
      await send({snapshotId:snapshot.snapshotId,files:preview.paths,planDigest:preview.digest})
      location.reload()
    }catch(error){invalidate();status.textContent=error.message+' 再度プレビューしてください。'}
  }
  dialog.showModal()
}


// Registration is confined to configured RTL roots. Profile compilation order
// remains unchanged until the project configuration is explicitly edited.
function openRtlImport(snapshot){
  const dialog=document.createElement('dialog')
  dialog.setAttribute('aria-label','RTL原文の登録')
  dialog.innerHTML=`<form><header><strong>RTL原文の登録</strong><button type="button" data-close>閉じる</button></header>
    <p>設定済み RTL ルート内の Verilog / SystemVerilog ファイルを指定します。原文とプロファイルの解析順は変更しません。</p>
    <label>プロジェクト相対パス（最大32件、1行に1件）<textarea data-files required rows="5" placeholder="rtl/top.sv"></textarea></label>
    <button data-preview>解析範囲を確認</button><div data-results></div>
    <label><input type="checkbox" data-confirm disabled> 登録対象と解析範囲を確認した</label>
    <button type="button" data-save disabled>原文を登録</button><p role="status" data-status></p></form>`
  document.body.append(dialog)
  const q=name=>dialog.querySelector('[data-'+name+']')
  let preview=null,generation=0
  function invalidate(){generation++;preview=null;q('confirm').checked=false;q('confirm').disabled=true
    q('save').disabled=true;q('results').replaceChildren()}
  async function send(body){
    const response=await fetch('/api/v1/rtl-import',{method:'POST',headers:{
      'Content-Type':'application/json','X-SAEL-Session':snapshot.session,'X-SAEL-Confirm':'yes'},body:JSON.stringify(body)})
    const data=await response.json()
    if(!response.ok)throw Error(data.message||'RTLを登録できません。')
    return data
  }
  q('files').oninput=invalidate
  q('close').onclick=()=>dialog.close()
  dialog.onclose=()=>{generation++;dialog.remove()}
  dialog.querySelector('form').onsubmit=async event=>{
    event.preventDefault();invalidate()
    const ticket=generation,files=q('files').value.split(/\r?\n/).map(s=>s.trim()).filter(Boolean)
    q('status').textContent='確認中…'
    try{
      const {data}=await send({snapshotId:snapshot.snapshotId,files})
      if(ticket!==generation)return
      const list=document.createElement('ul')
      for(const entry of data.entries){
        const item=document.createElement('li')
        item.textContent=entry.path+' · '+entry.id+' · '+({new:'新規',registered:'登録済み',conflict:'競合'}[entry.state]||entry.state)+
          ' · '+(entry.inProfileSources?'解析順に含まれる':'解析順に未追加')+(entry.protected?' · 暗号化記述あり、解析不可の可能性':'')
        list.append(item)
      }
      q('results').append(list)
      for(const problem of data.problems){const row=document.createElement('p');row.textContent=problem;q('results').append(row)}
      q('status').textContent=data.problems.length?'競合を解消してください。':'範囲確認が完了しました。'
      if(!data.problems.length&&data.planned.length){preview={files,digest:data.planDigest};q('confirm').disabled=false}
    }catch(error){if(ticket===generation)q('status').textContent=error.message}
  }
  q('confirm').onchange=()=>q('save').disabled=!preview||!q('confirm').checked
  q('save').onclick=async()=>{
    if(!preview||!q('confirm').checked)return
    const plan=preview,ticket=++generation
    q('save').disabled=true
    try{
      const result=await send({snapshotId:snapshot.snapshotId,files:plan.files,planDigest:plan.digest})
      if(ticket!==generation)return
      location.reload()
    }catch(error){if(ticket===generation){invalidate();q('status').textContent=error.message}}
  }
  dialog.showModal()
}

// Append only explicitly selected, registered RTL files to the active profile.
function openProfileSources(snapshot){
  const dialog=document.createElement('dialog')
  dialog.setAttribute('aria-label','解析順にRTLを追加')
  dialog.innerHTML=`<form><header><strong>解析順にRTLを追加</strong><button type="button" data-close>閉じる</button></header>
    <p>登録済みRTLを現在のプロファイルの末尾に追加します。既存の順序は保持します。</p>
    <label>登録済み相対パス（1行に1件、最大32件）<textarea data-files required rows="5"></textarea></label>
    <button>変更を確認</button><ol data-order></ol>
    <label><input type="checkbox" data-confirm disabled> 解析順の変更を確認した</label>
    <button type="button" data-save disabled>プロファイルを保存</button><p role="status" data-status></p></form>`
  document.body.append(dialog)
  const q=name=>dialog.querySelector('[data-'+name+']')
  let preview=null,generation=0
  function invalidate(){generation++;preview=null;q('order').replaceChildren()
    q('confirm').checked=false;q('confirm').disabled=true;q('save').disabled=true}
  async function send(body){
    const response=await fetch('/api/v1/profile-sources',{method:'POST',headers:{
      'Content-Type':'application/json','X-SAEL-Session':snapshot.session,'X-SAEL-Confirm':'yes'},body:JSON.stringify(body)})
    const data=await response.json()
    if(!response.ok)throw Error(data.message||'解析順を変更できません。')
    return data
  }
  q('files').oninput=invalidate
  q('close').onclick=()=>dialog.close()
  dialog.onclose=()=>{generation++;dialog.remove()}
  dialog.querySelector('form').onsubmit=async event=>{
    event.preventDefault();invalidate()
    const ticket=generation,files=q('files').value.split(/\r?\n/).map(s=>s.trim()).filter(Boolean)
    try{
      const {data}=await send({snapshotId:snapshot.snapshotId,files})
      if(ticket!==generation)return
      for(const path of data.after){const li=document.createElement('li');li.textContent=path+(data.added.includes(path)?' （追加）':'');q('order').append(li)}
      q('status').textContent=data.added.length?'変更内容を確認してください。':'指定ファイルはすでに含まれています。'
      if(data.added.length){preview={files,digest:data.planDigest};q('confirm').disabled=false}
    }catch(error){if(ticket===generation)q('status').textContent=error.message}
  }
  q('confirm').onchange=()=>q('save').disabled=!preview||!q('confirm').checked
  q('save').onclick=async()=>{
    if(!preview||!q('confirm').checked)return
    const plan=preview,ticket=++generation
    q('save').disabled=true
    try{await send({snapshotId:snapshot.snapshotId,files:plan.files,planDigest:plan.digest})
      if(ticket===generation)location.reload()
    }catch(error){if(ticket===generation){invalidate();q('status').textContent=error.message}}
  }
  dialog.showModal()
}
