export function setupOriginWorkbench(button,{request,snapshot}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview'
  dialog.setAttribute('aria-label','要求出自レビュー')
  dialog.innerHTML='<header><strong>要求出自レビュー</strong><button data-close>閉じる</button></header>'+
    '<label>原文範囲 <select data-scope></select></label> <label>分類 <select data-filter>'+
    '<option value="">すべて</option><option value="explicit_only">明示</option><option value="inferred_only">推論</option>'+
    '<option value="evidence_missing">根拠なし</option><option value="unproven">未証明</option>'+
    '<option value="GAP_CANDIDATE">仕様漏れ</option><option value="AMBIGUOUS">曖昧</option>'+
    '<option value="CONFLICT">矛盾</option><option value="stale">旧版</option></select></label>'+
    '<p role="status" data-status></p><div style="display:grid;grid-template-columns:1fr 1fr;gap:1rem">'+
    '<section><h3>原文根拠</h3><div data-source style="white-space:pre-wrap"></div></section>'+
    '<section><h3>候補・導出・公開条件</h3><pre data-detail></pre></section></div>'+
    '<div class="decision-scroll"><table><thead><tr><th>ID</th><th>出自</th><th>レビュー</th></tr></thead><tbody></tbody></table></div>'+
    '<nav><button data-prev>前へ</button><span data-page></span><button data-next>次へ</button></nav>'+
    '<label>担当 <input data-actor></label> <label>理由 <input data-reason></label> '+
    '<label><input type="checkbox" data-entails>原文が要求を規定</label> '+
    '<label><input type="checkbox" data-scope-confirm>適用範囲を確認</label> '+
    '<label><input type="checkbox" data-formula>式への変換を確認</label> '+
    '<label><input type="checkbox" data-adoption>外部規格の採用を確認</label> '+
    '<button data-review="APPROVED">承認</button> <button data-review="REJECTED">却下</button> '+
    '<button data-review="ON_HOLD">保留</button>'+
    '<label>診断の遷移 <select data-transition></select></label> <button data-move>遷移</button>'+
    '<details><summary>診断の確認情報</summary><label><input type="checkbox" data-confirm>探索範囲を確認済み</label>'+
    '<textarea data-found placeholder="発見根拠 JSON 配列"></textarea></details>'+
    '<details><summary>候補・診断を登録</summary><label>原子要求 run <input type="number" data-run></label>'+
    '<label>種別 <select data-kind><option value="candidate">要求候補</option><option value="finding">診断</option></select></label>'+
    '<textarea data-json rows="10" style="width:100%"></textarea><button data-submit>下書き登録</button></details>'
  document.body.append(dialog)
  const $=s=>dialog.querySelector(s)
  let scope=null,record=null,offset=0,next=null,active=null,detail=null
  async function load(){
    active?.abort();const controller=active=new AbortController()
    const params=new URLSearchParams({snapshot:snapshot.snapshotId,offset:String(offset),limit:'50'})
    if(scope)params.set('scope',scope)
    if(record)params.set('record',record)
    if($('[data-filter]').value)params.set('category',$('[data-filter]').value)
    $('[data-status]').textContent='取得中…';$('tbody').replaceChildren()
    $('[data-prev]').disabled=!offset;$('[data-next]').disabled=true
    try{
      const res=await request('/api/v1/origin-workbench?'+params,{signal:controller.signal,
        headers:{'X-SAEL-Session':snapshot.session||''}})
      const body=await res.json()
      if(!res.ok)throw Error(body.message||'取得できません')
      const data=body.data
      if(!scope){
        const select=$('[data-scope]');select.replaceChildren()
        for(const s of data.scopes)select.append(new Option(s.scopeId,s.scopeId))
        scope=select.value||null
        if(scope){load();return}
        $('[data-status]').textContent='原文範囲が未登録です。';return
      }
      for(const item of data.items){
        const tr=document.createElement('tr')
        for(const v of [item.id,item.origin||item.kind,item.review||item.resolution]){
          const td=document.createElement('td');td.textContent=v||'—';tr.append(td)
        }
        tr.tabIndex=0;const choose=()=>{
          for(const s of ['[data-entails]','[data-scope-confirm]','[data-formula]','[data-adoption]'])$(s).checked=false
          record=item.id;load()
        }
        tr.onclick=choose;tr.onkeydown=e=>{if(e.key==='Enter')choose()};$('tbody').append(tr)
      }
      next=data.nextOffset;detail=data.detail
      $('[data-status]').textContent='対象 '+(data.total||0)+' 件'+(detail&&!detail.current?' · 旧版':'')
      $('[data-page]').textContent=data.total?String(offset+1)+'–'+Math.min(offset+50,data.total):'0 件'
      $('[data-next]').disabled=next==null
      $('[data-source]').replaceChildren()
      for(const ev of detail?.item?.sourceEvidence||[]){
        const p=document.createElement('p'), source=detail.sources[ev.occurrenceId]
        p.textContent=ev.occurrenceId+' / '+ev.revisionId+' / '+ev.locatorRef+'\n'
        if(source&&source.text.includes(ev.quote)){
          const at=source.text.indexOf(ev.quote),mark=document.createElement('mark');mark.textContent=ev.quote
          p.append(source.text.slice(0,at),mark,source.text.slice(at+ev.quote.length))
        }else p.append(ev.quote||'')
        $('[data-source]').append(p)
      }
      $('[data-detail]').textContent=detail?JSON.stringify({item:detail.item,gates:detail.gates,
        eligibleForRegistration:detail.eligibleForRegistration,
        dependentPreview:detail.dependentPreview,history:detail.history},null,2):''
      for(const b of dialog.querySelectorAll('[data-review]'))
        b.disabled=!detail?.current||!detail.item.origin
      const select=$('[data-transition]');select.replaceChildren()
      for(const t of detail?.transitions||[])select.append(new Option(t,t))
      $('[data-move]').disabled=!detail?.current||!select.value
    }catch(e){if(!controller.signal.aborted)$('[data-status]').textContent=e.message}
  }
  async function act(action,payload){
    const actor=$('[data-actor]').value.trim(),reason=$('[data-reason]').value.trim()
    if(!scope||!actor||!reason){$('[data-status]').textContent='範囲・担当・理由を指定してください。';return}
    try{
      const res=await request('/api/v1/origin-action',{method:'POST',headers:{'Content-Type':'application/json',
        'X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
        body:JSON.stringify({snapshot:snapshot.snapshotId,scope,action,payload,actor,reason})})
      const body=await res.json()
      if(!res.ok)throw Error(body.message||'保存できません')
      load()
    }catch(e){$('[data-status]').textContent=e.message}
  }
  $('[data-scope]').onchange=()=>{scope=$('[data-scope]').value;record=null;offset=0;load()}
  $('[data-filter]').onchange=()=>{record=null;offset=0;load()}
  $('[data-prev]').onclick=()=>{offset=Math.max(0,offset-50);record=null;load()}
  $('[data-next]').onclick=()=>{if(next!=null){offset=next;record=null;load()}}
  for(const b of dialog.querySelectorAll('[data-review]'))b.onclick=()=>act('review',{id:record,value:b.dataset.review,
    humanReview:{sourceEntails:$('[data-entails]').checked,scopeConfirmed:$('[data-scope-confirm]').checked,
      formulaReviewed:$('[data-formula]').checked,adoptionConfirmed:$('[data-adoption]').checked}})
  $('[data-move]').onclick=()=>{
    try{act('transition',{id:record,value:$('[data-transition]').value,
      humanReview:{reviewer:$('[data-actor]').value.trim(),scopesConfirmed:$('[data-confirm]').checked},
      foundIn:$('[data-found]').value.trim()?JSON.parse($('[data-found]').value):null})}
    catch(e){$('[data-status]').textContent=e.message}
  }
  $('[data-submit]').onclick=()=>{
    try{const item=JSON.parse($('[data-json]').value);record=item.candidateId||item.findingId
      act('submit',{run:Number($('[data-run]').value),kind:$('[data-kind]').value,item})}
    catch(e){$('[data-status]').textContent=e.message}
  }
  $('[data-close]').onclick=()=>dialog.close()
  dialog.onclose=()=>active?.abort()
  button.onclick=()=>{scope=null;record=null;offset=0;dialog.showModal();load()}
}
