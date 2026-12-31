import {coalesceFrame} from '../rendering/coalesce-frame.mjs'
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
    '<p role="status" data-status></p><div data-canvas style="position:relative;display:grid;grid-template-columns:1fr 1fr;gap:1rem">'+
    '<section><h3>原文根拠</h3><div data-source style="white-space:pre-wrap"></div></section>'+
    '<section><h3>候補・導出・公開条件</h3><p data-states></p><div data-gates></div>'+
    '<div data-refs></div><div data-context></div>'+
    '<details><summary>候補・導出・履歴の詳細</summary><pre data-detail></pre></details></section>'+
    '<svg data-links aria-hidden="true" style="position:absolute;inset:0;width:100%;height:100%;overflow:visible;pointer-events:none"></svg></div>'+
    '<div class="decision-scroll"><table><thead><tr><th>ID</th><th>出自</th><th>レビュー</th></tr></thead><tbody></tbody></table></div>'+
    '<nav><button data-prev>前へ</button><span data-page></span><button data-next>次へ</button></nav>'+
    '<label>担当 <input data-actor></label> <label>理由 <input data-reason></label> '+
    '<label><input type="checkbox" data-entails>原文が要求を規定</label> '+
    '<label><input type="checkbox" data-scope-confirm>適用範囲を確認</label> '+
    '<label><input type="checkbox" data-formula>式への変換を確認</label> '+
    '<label><input type="checkbox" data-adoption>外部規格の採用を確認</label> '+
    '<button data-review="APPROVED">承認</button> <button data-review="REJECTED">却下</button> '+
    '<button data-review="ON_HOLD">保留</button>'+
    '<section data-approval-preview hidden><h3 tabindex="-1">承認前の影響確認</h3><div data-preview-body></div>'+
    '<button type="button" data-confirm-approval>この候補を承認</button> '+
    '<button type="button" data-cancel-approval>戻る</button></section>'+
    '<label>診断の遷移 <select data-transition></select></label> <button data-move>遷移</button>'+
    '<details><summary>診断の確認情報</summary><label><input type="checkbox" data-confirm>探索範囲を確認済み</label>'+
    '<textarea data-found placeholder="発見根拠 JSON 配列"></textarea></details>'+
    '<details><summary>候補・診断を登録</summary><label>原子要求 run <input type="number" data-run></label>'+
    '<label>種別 <select data-kind><option value="candidate">要求候補</option><option value="finding">診断</option></select></label>'+
    '<textarea data-json rows="10" style="width:100%"></textarea><button data-submit>下書き登録</button></details>'
  document.body.append(dialog)
  const $=s=>dialog.querySelector(s)
  let scope=null,record=null,offset=0,next=null,active=null,detail=null,acting=false
  function selectRecord(id){
    for(const s of ['[data-entails]','[data-scope-confirm]','[data-formula]','[data-adoption]'])$(s).checked=false
    record=id;load()
  }
  function drawLinks(){
    const svg=$('[data-links]'), canvas=$('[data-canvas]');svg.replaceChildren()
    if(!dialog.open||!detail)return
    const base=canvas.getBoundingClientRect(), target=$('[data-states]').getBoundingClientRect()
    for(const mark of dialog.querySelectorAll('[data-source] mark')){
      const r=mark.getBoundingClientRect(), x1=r.right-base.left, y1=r.top+r.height/2-base.top
      const x2=target.left-base.left,y2=target.top+target.height/2-base.top,mid=(x1+x2)/2
      const path=document.createElementNS('http://www.w3.org/2000/svg','path')
      path.setAttribute('d',`M ${x1} ${y1} C ${mid} ${y1} ${mid} ${y2} ${x2} ${y2}`)
      path.setAttribute('fill','none');path.setAttribute('stroke','#38a6d8')
      path.setAttribute('stroke-width','1.6');svg.append(path)
    }
  }
  const scheduleLinks=coalesceFrame(drawLinks)
  new ResizeObserver(scheduleLinks).observe($('[data-canvas]'))
  async function load(){
    active?.abort();const controller=active=new AbortController()
    detail=null
    $('[data-approval-preview]').hidden=true
    for(const b of dialog.querySelectorAll('[data-review]'))b.disabled=true
    $('[data-move]').disabled=true
    for(const s of ['[data-source]','[data-states]','[data-detail]','[data-gates]','[data-refs]','[data-context]','[data-links]'])
      $(s).replaceChildren()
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
      if(controller.signal.aborted||active!==controller)return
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
        tr.tabIndex=0;tr.setAttribute('aria-selected',String(item.id===record));const choose=()=>selectRecord(item.id)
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
      const item=detail?.item
      $('[data-states]').textContent=item?[item.candidateId||item.findingId,item.origin||item.kind,
        'レビュー '+(item.reviewState||'—'),'証明 '+(item.derivation?.status||'対象外'),
        '公開 '+(item.publicationState||'—'),detail.current?'現行版':'旧版'].join(' · '):''
      const gates=$('[data-gates]');gates.replaceChildren()
      for(const [use,issues] of Object.entries(detail?.gates||{})){
        const row=document.createElement('p')
        row.textContent=use+' · '+(issues.length?issues.join(' / '):'利用条件を満たす')
        gates.append(row)
      }
      const refs=$('[data-refs]');refs.replaceChildren()
      for(const [label,ids] of [['前提',item?.premises],['関連要求',item?.relatedRequirementRefs],
                                ['依存候補',detail?.dependentPreview]]){
        if(!ids?.length)continue
        const row=document.createElement('p');row.append(label+' ')
        for(const id of ids){
          const b=document.createElement('button');b.textContent=id
          b.onclick=()=>selectRecord(id);row.append(b)
        }
        refs.append(row)
      }
      const context=$('[data-context]');context.replaceChildren()
      for(const [label,value] of [['導出式',item?.derivation?.expression],['反例',item?.derivation?.counterexample],
        ['推論過程',item?.reasoning],['代替解釈',item?.alternativeInterpretations],
        ['探索済み範囲',item?.searchedScopes],['未確認参照',item?.unresolvedReferences]]){
        if(!value||Array.isArray(value)&&!value.length)continue
        const row=document.createElement('p')
        row.textContent=label+' · '+(typeof value==='string'?value:JSON.stringify(value))
        context.append(row)
      }
      scheduleLinks()
      for(const b of dialog.querySelectorAll('[data-review]'))
        b.disabled=!detail?.current||!detail.item.origin
      const select=$('[data-transition]');select.replaceChildren()
      for(const t of detail?.transitions||[])select.append(new Option(t,t))
      $('[data-move]').disabled=!detail?.current||!select.value
    }catch(e){if(!controller.signal.aborted)$('[data-status]').textContent=e.message}
  }
  async function act(action,payload){
    if(acting)return
    const actor=$('[data-actor]').value.trim(),reason=$('[data-reason]').value.trim()
    if(!scope||!actor||!reason){$('[data-status]').textContent='範囲・担当・理由を指定してください。';return}
    acting=true
    try{
      const res=await request('/api/v1/origin-action',{method:'POST',headers:{'Content-Type':'application/json',
        'X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
        body:JSON.stringify({snapshot:snapshot.snapshotId,scope,action,payload,actor,reason})})
      const body=await res.json()
      if(!res.ok)throw Error(body.message||'保存できません')
      load()
    }catch(e){$('[data-status]').textContent=e.message}
    finally{acting=false}
  }
  $('[data-scope]').onchange=()=>{scope=$('[data-scope]').value;record=null;offset=0;load()}
  $('[data-filter]').onchange=()=>{record=null;offset=0;load()}
  $('[data-prev]').onclick=()=>{offset=Math.max(0,offset-50);record=null;load()}
  $('[data-next]').onclick=()=>{if(next!=null){offset=next;record=null;load()}}
  const reviewPayload=value=>({id:record,value,
    humanReview:{sourceEntails:$('[data-entails]').checked,scopeConfirmed:$('[data-scope-confirm]').checked,
      formulaReviewed:$('[data-formula]').checked,adoptionConfirmed:$('[data-adoption]').checked}})
  for(const b of dialog.querySelectorAll('[data-review]'))b.onclick=()=>{
    if(b.dataset.review!=='APPROVED'){act('review',reviewPayload(b.dataset.review));return}
    if(!detail?.current||!detail.item?.origin||!record)return
    const body=$('[data-preview-body]');body.replaceChildren()
    const item=detail.item
    for(const [label,value] of [['候補',record],['要求',item.statement],['適用範囲',item.scope],
      ['出自',item.origin],['前提',item.premises],['依存候補',detail.dependentPreview],
      ['検証義務','この画面では影響先を確定していません。']]){
      const row=document.createElement('p')
      row.textContent=label+' · '+(value==null?'未記録':typeof value==='string'?value:JSON.stringify(value))
      body.append(row)
    }
    if(detail.dependentPreviewTruncated){const note=document.createElement('p');note.textContent='依存候補の表示は先頭100件です。';body.append(note)}
    $('[data-approval-preview]').hidden=false
    $('[data-approval-preview] h3').focus()
    $('[data-confirm-approval]').onclick=()=>{
      if(detail?.item!==item||record!==(item.candidateId||item.findingId)||!detail.current)return
      act('review',reviewPayload('APPROVED'))
    }
  }
  $('[data-cancel-approval]').onclick=()=>{$('[data-approval-preview]').hidden=true}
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
