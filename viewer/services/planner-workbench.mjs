export function setupPlannerWorkbench(button,{request,snapshot}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview'
  dialog.setAttribute('aria-label','AIタスク計画')
  dialog.innerHTML='<header><strong>AIタスク計画</strong><button data-close>閉じる</button></header>'+
    '<p>計画は実行や要求の承認を意味しません。</p>'+
    '<label>状態 <select data-status-filter><option value="">すべて</option><option>PLANNED</option>'+
    '<option>BLOCKED</option><option>SUPERSEDED</option></select></label><p role="status" data-status></p>'+
    '<div style="display:grid;grid-template-columns:1fr 2fr;gap:1rem"><section>'+
    '<div class="decision-scroll"><table><thead><tr><th>タスク</th><th>状態</th></tr></thead><tbody></tbody></table></div>'+
    '<nav><button data-prev>前へ</button><span data-page></span><button data-next>次へ</button></nav></section>'+
    '<section><h3>主原文と期待義務</h3><pre data-primary></pre><h3>補助文脈</h3><pre data-context></pre>'+
    '<h3>予算・依存</h3><pre data-budget></pre></section></div>'+
    '<details><summary>分割・統合</summary><p>同じ shard のタスクを選択して差分を確認します。</p>'+
    '<select data-operation><option value="split">分割</option><option value="merge">統合</option></select> '+
    '<select data-reason-code><option>BUDGET_EXCEEDED</option><option>OUTPUT_TRUNCATED</option></select> '+
    '<label>担当 <input data-actor></label> <label>理由 <input data-reason></label> '+
    '<button data-preview>差分を確認</button> <button data-save disabled>保存</button><pre data-diff></pre></details>'+
    '<details><summary>予算・品質上限の再計画プレビュー</summary>'+
    '<p>選択タスクの shard を新しい設定で試算します。品質評価は未実行です。</p>'+
    '<textarea data-budget-options rows="10" style="width:100%"></textarea>'+
    '<button data-budget-preview>割当差分を試算</button><pre data-budget-diff></pre></details>'
  dialog.insertAdjacentHTML('beforeend','<details><summary>永続実行台帳・再開</summary>'+
    '<p>選択タスクの状態を取得してから操作します。手動引継ぎは外部送信を行いません。</p>'+
    '<button data-run-load>状態を取得</button> <button data-run-package>引継ぎ JSON</button>'+
    '<pre data-run-state></pre><label>担当 <input data-run-actor></label> '+
    '<label>理由 <input data-run-reason></label> '+
    '<select data-run-op><option value="initialize">台帳作成</option><option value="claim">取得・開始</option>'+
    '<option value="pause">停止要求</option><option value="resume">再開待ちに戻す</option>'+
    '<option value="recover">期限切れ lease 復旧</option>'+
    '<option value="preview-contract">構造化 JSONL プレビュー</option><option value="submit-contract">構造化 JSONL 検査・登録</option>'+
    '<option value="resolve-output">意味的診断のレビュー</option></select> '+
    '<button data-run-apply disabled>操作を実行</button>'+
    '<label>結果 JSON <textarea data-run-payload rows="6" style="width:100%"></textarea></label></details>')
  document.body.append(dialog)
  const $=s=>dialog.querySelector(s)
  let offset=0,next=null,task=null,active=null,shardDigest=null,previewDigest=null,selection=new Map()
  let runDigest=null
  async function runRead(pkg=false){
    if(!task)return
    const selected=task
    try{
      const q=new URLSearchParams({snapshot:snapshot.snapshotId,task:selected,...(pkg?{package:'1'}:{})})
      const res=await request('/api/v1/run-workbench?'+q,{headers:{'X-SAEL-Session':snapshot.session||''}})
      const body=await res.json()
      if(!res.ok)throw Error(body.message||'台帳を取得できません')
      if(task!==selected)return
      const d=body.data
      runDigest=d.shardDigest
      $('[data-run-state]').textContent=JSON.stringify(d,null,2)
      $('[data-run-apply]').disabled=!runDigest
      if(pkg&&d.attempt)$('[data-run-payload]').value=JSON.stringify(
        $('[data-run-op]').value.includes('contract')?
          {attempt:d.attempt,generation:d.generation,raw:JSON.stringify(d.contractHeader)+'\n'}:
        $('[data-run-op]').value.includes('output')?
          {attempt:d.attempt,generation:d.generation,raw:'',finish:null,usage:null}:
          {attempt:d.attempt,generation:d.generation,inputDigest:d.inputDigest,results:{}},null,2)
    }catch(e){$('[data-run-state]').textContent=e.message}
  }
  $('[data-run-load]').onclick=()=>runRead()
  $('[data-run-package]').onclick=()=>runRead(true)
  $('[data-run-apply]').onclick=async()=>{
    try{
      const actor=$('[data-run-actor]').value.trim(),reason=$('[data-run-reason]').value.trim()
      if(!task||!runDigest||!actor||!reason)throw Error('状態取得、担当、理由が必要です')
      const operation=$('[data-run-op]').value
      const payload=(operation.includes('output')||operation.includes('contract'))?JSON.parse($('[data-run-payload]').value):null
      if(!window.confirm('選択タスクに操作 '+operation+' を実行しますか？'))return
      const res=await request('/api/v1/run-action',{method:'POST',headers:{'Content-Type':'application/json',
        'X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
        body:JSON.stringify({snapshot:snapshot.snapshotId,task,operation,actor,reason,shardDigest:runDigest,payload})})
      const body=await res.json()
      if(!res.ok)throw Error(body.message||'操作できません')
      $('[data-run-state]').textContent=JSON.stringify(body.data,null,2)
      runDigest=null;$('[data-run-apply]').disabled=true
    }catch(e){$('[data-run-state]').textContent=e.message}
  }
  async function load(){
    runDigest=null;$('[data-run-apply]').disabled=true
    active?.abort();const controller=active=new AbortController()
    const params=new URLSearchParams({snapshot:snapshot.snapshotId,offset:String(offset),limit:'50'})
    if(task)params.set('task',task)
    if($('[data-status-filter]').value)params.set('status',$('[data-status-filter]').value)
    $('[data-status]').textContent='取得中…';$('tbody').replaceChildren()
    $('[data-prev]').disabled=!offset;$('[data-next]').disabled=true
    try{
      const res=await request('/api/v1/planner-workbench?'+params,{signal:controller.signal,
        headers:{'X-SAEL-Session':snapshot.session||''}})
      const body=await res.json()
      if(!res.ok)throw Error(body.message||'計画を取得できません')
      const data=body.data
      if(!data.available){$('[data-status]').textContent='計画データベースが未登録です。';return}
      const m=data.meta
      $('[data-status]').textContent=m.planId+' · 期待義務 '+m.expected+' · shard '+data.storedShards+'/'+m.shardCount+
        ' · タスク '+data.stats.tasks+' · blocked '+data.stats.blocked+
        ' · 推定入力 '+(data.stats.primaryTokens+data.stats.supplementaryTokens)+' · 出力 '+data.stats.outputTokens+
        (data.stale?' · 旧版':m.provisional?' · 暫定':'')
      for(const item of data.items){
        const tr=document.createElement('tr')
        const choice=document.createElement('input');choice.type='checkbox';choice.checked=selection.has(item.id)
        choice.disabled=item.status==='SUPERSEDED';choice.setAttribute('aria-label',item.id+' を選択')
        choice.onclick=e=>e.stopPropagation()
        choice.onchange=()=>{
          if(choice.checked)selection.set(item.id,item.shard);else selection.delete(item.id)
          previewDigest=null;$('[data-save]').disabled=true
          task=item.id;load()
        }
        const cell=document.createElement('td');cell.append(choice,item.id);tr.append(cell)
        const state=document.createElement('td');state.textContent=item.status;tr.append(state)
        tr.tabIndex=0;const choose=()=>{task=item.id;load()}
        tr.onclick=choose;tr.onkeydown=e=>{if(e.key==='Enter')choose()};$('tbody').append(tr)
      }
      next=data.nextOffset
      $('[data-page]').textContent=data.total?(offset+1)+'–'+Math.min(offset+50,data.total):'0 件'
      $('[data-next]').disabled=next==null
      $('[data-primary]').textContent=data.detail?JSON.stringify({obligations:data.detail.obligations,
        sources:Object.fromEntries(data.detail.obligations.map(o=>[o.sourceRef,data.detail.sources[o.sourceRef]]))},null,2):''
      $('[data-context]').textContent=data.detail?JSON.stringify(data.detail.supplementary.map(s=>
        ({...s,source:data.detail.sources[s.occurrenceId]})),null,2):''
      $('[data-budget]').textContent=data.detail?JSON.stringify({budget:data.detail.task.budget,
        manifest:data.detail.task.budgetManifest,
        dependencies:data.detail.task.dependencies,diagnostics:data.detail.task.diagnostics,
        blockReason:data.detail.task.blockReason},null,2):JSON.stringify(m.diagnostics,null,2)
      shardDigest=data.detail?.shardDigest||null
      if(data.detail?.budgetConfig){
        const c=data.detail.budgetConfig
        $('[data-budget-options]').value=JSON.stringify({profile:c.profile,limits:c.limits,reserves:c.reserves,
          correction:c.correction,policy_revision:c.policyRevision},null,2)
      }
      $('[data-budget-preview]').disabled=!task||data.stale
    }catch(e){if(!controller.signal.aborted)$('[data-status]').textContent=e.message}
  }
  $('[data-status-filter]').onchange=()=>{offset=0;task=null;selection.clear();previewDigest=null;$('[data-save]').disabled=true;load()}
  $('[data-prev]').onclick=()=>{offset=Math.max(0,offset-50);task=null;load()}
  $('[data-next]').onclick=()=>{if(next!=null){offset=next;task=null;load()}}
  for(const s of ['[data-operation]','[data-reason-code]','[data-actor]','[data-reason]'])
    $(s).oninput=()=>{previewDigest=null;$('[data-save]').disabled=true}
  async function revise(commit){
    const actor=$('[data-actor]').value.trim(),reason=$('[data-reason]').value.trim()
    if(!actor||!reason||!shardDigest||!selection.size||new Set(selection.values()).size!==1){
      $('[data-diff]').textContent='同一 shard のタスク、担当、理由を指定してください。';return
    }
    if(commit&&!previewDigest)return
    try{
      const res=await request('/api/v1/planner-revise',{method:'POST',headers:{'Content-Type':'application/json',
        'X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
        body:JSON.stringify({snapshot:snapshot.snapshotId,tasks:[...selection.keys()],
          operation:$('[data-operation]').value,splitReason:$('[data-reason-code]').value,actor,reason,
          shardDigest,previewDigest:commit?previewDigest:null,commit})})
      const body=await res.json()
      if(!res.ok)throw Error(body.message||'変更できません')
      if(commit){selection.clear();task=null;previewDigest=null;$('[data-save]').disabled=true;load();return}
      previewDigest=body.data.previewDigest;$('[data-diff]').textContent=JSON.stringify(body.data.diff,null,2)
      $('[data-save]').disabled=false
    }catch(e){$('[data-diff]').textContent=e.message}
  }
  $('[data-preview]').onclick=()=>revise(false)
  $('[data-save]').onclick=()=>revise(true)
  $('[data-budget-preview]').onclick=async()=>{
    try{
      const options=JSON.parse($('[data-budget-options]').value)
      const res=await request('/api/v1/budget-preview',{method:'POST',headers:{'Content-Type':'application/json',
        'X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
        body:JSON.stringify({snapshot:snapshot.snapshotId,task,options})})
      const body=await res.json()
      if(!res.ok)throw Error(body.message||'試算できません')
      $('[data-budget-diff]').textContent=JSON.stringify(body.data,null,2)
    }catch(e){$('[data-budget-diff]').textContent=e.message}
  }
  $('[data-close]').onclick=()=>dialog.close()
  dialog.onclose=()=>active?.abort()
  button.onclick=()=>{offset=0;task=null;selection.clear();previewDigest=null;$('[data-save]').disabled=true;dialog.showModal();load()}
}
