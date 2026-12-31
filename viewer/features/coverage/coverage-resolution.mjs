// Read-only UI for the coverage_resolution API. The caller supplies the scoped transport.
// Only source-family references are valid Source Coverage Map identities.
export function coverageWorkTarget(family){
  const n=Number(String(family).replace('COV-',''))
  if([1,2,3,4,5,6,8,11].includes(n))return {kind:'source',id:'source-map-open'}
  const tools={7:'ai-planner-open',9:'ai-spec-review-open',10:'ai-spec-review-open',
    12:'relation-map',13:'relation-map',14:'decision-preview-open',15:'interaction-preview-open',
    16:'interaction-preview-open',17:'interaction-preview-open',18:'interaction-preview-open',
    19:'formal-verification-open',20:'human-review-open',21:'rtl-semantic-review-open',
    22:'verification-plan-open',23:'verification-sources-open',24:'regression-management-open'}
  return tools[n]?{kind:'tool',id:tools[n]}:null
}

export function mountCoverageResolution(host,{api,metricId,binding,openTarget=()=>{},openTool=()=>{},downloadCsv=null}){
  const el=(tag,text)=>{const n=document.createElement(tag);if(text!=null)n.textContent=String(text);return n}
  const button=(text,fn)=>{const n=el('button',text);n.type='button';n.onclick=fn;return n}
  const root=el('section'), heading=el('h3','残件解消と版比較'), status=el('p'), controls=el('nav')
  status.setAttribute('role','status')
  const body=el('div'), actions=el('nav'), detail=el('section'), context=el('div')
  body.style.cssText='max-height:48vh;overflow:auto'
  root.append(heading,status,context,controls,body,actions,detail);host.replaceChildren(root)
  let mode='residual',view='remaining',offset=0,next=null,controller=null,downloadController=null,dead=false
  let choices=[],selected=new Set(),history=[],old=null,group=null,selectedGroups=new Set()
  let workContext=null
  let residualReady=false,residualIndex=-1
  let batchKey='',batchOffset=0,batchDone=false
  function clearSelection(){
    selected.clear()
    batchKey='';batchOffset=0;batchDone=false
    controller?.abort()
    detail.replaceChildren();context.replaceChildren()
  }
  const choose=el('select');choose.setAttribute('aria-label','残件の分類')
  for(const [v,label] of Object.entries({remaining:'承認・除外の残件',unprocessed:'未処理',unmet:'指標未達',
    unapproved:'未承認',excluded:'承認済み除外',all:'元の分母全体'})){
    const o=el('option',label);o.value=v;choose.append(o)
  }
  choose.onchange=()=>{clearSelection();view=choose.value;mode='residual';offset=0;load()}
  const historySelect=el('select');historySelect.setAttribute('aria-label','比較元の版');historySelect.hidden=true
  const compareButton=button('版を比較',async()=>{
    if(historySelect.hidden){
      await getHistory();return
    }
    if(!historySelect.value)return
    old=choices[Number(historySelect.value)];mode='compare';offset=0;detail.replaceChildren();load()
  })
  const residualButton=button('残件へ戻る',()=>{mode='residual';offset=0;detail.replaceChildren();load()})
  const groupButton=button('グループ集計',()=>{mode='groups';offset=0;detail.replaceChildren();load()})
  const clearGroup=button('グループ絞り込み解除',()=>{clearSelection();group=null;mode='residual';offset=0;load()})
  controls.append(choose,historySelect,compareButton,groupButton,residualButton,clearGroup)
  const prev=button('前へ',()=>{offset=Math.max(0,offset-50);load()})
  const following=button('次へ',()=>{if(next!=null){offset=next;load()}})
  const previewButton=button('選択対象の再処理をプレビュー',()=>preview())
  const batch=button('条件から最大200件を選択（選択を置換）',async()=>{
    if(mode!=='residual'||!residualReady)return
    const key=JSON.stringify([metricId,view,group])
    if(key!==batchKey){batchKey=key;batchOffset=0;batchDone=false}
    if(batchDone)return
    const signal=begin();batch.disabled=true;detail.replaceChildren()
    try{
      const data=await api('selection',{snapshotId:metricId,view,...(group?{group}:{}),offset:batchOffset},signal)
      if(signal.aborted||dead)return
      if(data.snapshotId!==metricId)throw Error('指標の版が変更されました。')
      selected=new Set(data.ids);batchOffset=data.nextOffset??0;batchDone=data.nextOffset==null
      batch.textContent=batchDone?'条件の末尾まで選択済み':'条件の次の最大200件を選択（選択を置換）'
      for(const check of body.querySelectorAll('[data-member-id]'))check.checked=selected.has(check.dataset.memberId)
      status.textContent='条件一致 '+data.total+' 件 · '+data.ids.length+' 件を選択 · '+
        (data.nextOffset==null?'末尾まで取得':'次の開始位置 '+data.nextOffset)+' · 実行は未開始'
      updateActions()
    }catch(error){if(!signal.aborted)status.textContent=error.message}
    finally{batch.disabled=!residualReady||mode!=='residual'||batchDone}
  })
  const nextResidual=button('次の残件',async()=>{
    const targets=[...body.querySelectorAll('[data-residual-target]')]
    if(residualIndex+1>=targets.length&&next!=null){
      offset=next
      await load()
      const first=body.querySelector('[data-residual-target]')
      if(first){residualIndex=0;first.focus();first.scrollIntoView({block:'nearest'})}
      return
    }
    if(!targets.length)return
    residualIndex=(residualIndex+1)%targets.length
    const target=targets[residualIndex]
    target.focus();target.scrollIntoView({block:'nearest'})
  })
  const clear=button('選択を解除',()=>{clearSelection();updateActions();load()})
  const assignments=button('割当履歴',async()=>{
    const signal=begin();detail.replaceChildren(el('p','割当履歴を取得中…'))
    try{
      const r=await api('assignments',{snapshotId:metricId,offset:0},signal)
      if(signal.aborted||dead)return
      detail.replaceChildren(el('h4','再処理の割当履歴'))
      function showRequest(item){
        const section=el('section')
        section.append(el('pre',JSON.stringify(item,null,2)))
        const inspect=button('割当対象の根拠を表示',async()=>{
          try{
            const p=await api('preview',{snapshotId:metricId,ids:item.targets},signal)
            if(signal.aborted||dead)return
            const list=el('div')
            for(const x of p.targets){const row=el('p',x.id+' · ');row.append(references(x.id,x.refs,x.refCount));list.append(row)}
            for(const x of p.skipped)list.append(el('p',x.id+' · '+x.reason))
            inspect.replaceWith(list)
          }catch(error){if(!signal.aborted)section.append(el('p',error.message))}
        })
        section.append(inspect)
        if(item.family==='COV-004'){
          const output=el('pre')
          const prepare=button('観点再処理キューの内容を確認',async()=>{
            prepare.disabled=true;output.textContent='確認中…'
            try{
              const p=await api('queue-preview',{snapshotId:metricId,requestId:item.requestId},signal)
              if(signal.aborted||dead)return
              output.textContent=JSON.stringify(p.plan,null,2)
              const enqueue=button('確認した対象をキューに登録',async()=>{
                enqueue.disabled=true
                try{
                  const r=await api('queue',{snapshotId:metricId,requestId:item.requestId,previewDigest:p.previewDigest})
                  output.textContent=JSON.stringify(r,null,2);enqueue.remove()
                }catch(error){output.textContent=error.message+' · 登録状態を再確認してください。';enqueue.replaceWith(prepare);prepare.disabled=false}
              })
              prepare.replaceWith(enqueue)
            }catch(error){if(!signal.aborted){output.textContent=error.message;prepare.disabled=false}}
          })
          section.append(prepare,output)
        }
        detail.append(section)
      }
      for(const item of r.items)showRequest(item)
      if(!r.items.length)detail.append(el('p','割当はありません。'))
      function addNext(offset){
        if(offset==null)return
        const more=button('次の履歴',async()=>{
          const page=await api('assignments',{snapshotId:metricId,offset},signal)
          if(signal.aborted||dead)return
          more.remove();for(const item of page.items)showRequest(item)
          addNext(page.nextOffset)
        });detail.append(more)
      }
      addNext(r.nextOffset)
    }catch(error){if(!signal.aborted)detail.replaceChildren(el('p',error.message))}
  })
  const csv=button('表示条件を CSV 出力',async()=>{
    if(!downloadCsv||mode!=='residual')return
    downloadController?.abort();downloadController=new AbortController();const signal=downloadController.signal
    csv.disabled=true
    try{
      const blob=await downloadCsv({snapshotId:metricId,view,...(group?{group}:{})},signal)
      if(signal.aborted||dead)return
      if(!(blob instanceof Blob))throw Error('CSV データを取得できませんでした。')
      const url=URL.createObjectURL(blob),a=el('a');a.href=url
      a.download='coverage-'+String(metricId).replace(/[^A-Za-z0-9_-]/g,'_').slice(0,100)+'.csv'
      document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000)
    }catch(error){if(!signal.aborted)detail.replaceChildren(el('p',error.message))}
    finally{if(!signal.aborted)csv.disabled=false}
  })
  csv.hidden=!downloadCsv
  actions.append(prev,following,nextResidual,batch,previewButton,clear,csv,assignments)
  function updateActions(){
    previewButton.disabled=mode!=='residual'||!residualReady||!selected.size
    batch.disabled=mode!=='residual'||!residualReady||(batchDone&&batchKey===JSON.stringify([metricId,view,group]))
    if(batchKey!==JSON.stringify([metricId,view,group]))batch.textContent='条件から最大200件を選択（選択を置換）'
    previewButton.textContent='再処理プレビュー ('+selected.size+'/200)'
    clear.disabled=!selected.size
    csv.hidden=!downloadCsv||mode!=='residual'
    nextResidual.disabled=mode!=='residual'||(!next&&!body.querySelector('[data-residual-target]'))
  }
  function begin(){controller?.abort();downloadController?.abort();csv.disabled=false
    controller=new AbortController();return controller.signal}
  function cell(tr,content,tag='td'){
    const c=el(tag);if(content instanceof Node)c.append(content);else c.textContent=content??'—';tr.append(c)
  }
  function hasGeneratedCell(){return ['COV-014','COV-015','COV-016','COV-017','COV-018'].includes(root.dataset.family)}
  async function showGeneratedCell(id){
    const signal=begin();detail.replaceChildren(el('p','生成セルを取得中…'))
    try{
      const result=await api('generated-cell',{snapshotId:metricId,memberId:id},signal)
      if(signal.aborted||dead)return
      detail.replaceChildren(el('h4','対象セル · '+id),el('p','実行 '+result.runId+(result.ordinal!=null?' · 番号 '+result.ordinal:'')+
        (result.target?' · 対象 '+result.target:'')),result.cell==null?el('p','このセルは未生成です。'):
        el('pre',JSON.stringify(result.cell,null,2)))
    }catch(error){if(!signal.aborted)detail.replaceChildren(el('p',error.message))}
  }
  function references(id,refs=[],count=refs.length){
    const box=el('span')
    if(!refs.length){box.textContent='参照なし';return box}
    if(hasGeneratedCell()){box.append(button('対象セルを表示',()=>showGeneratedCell(id)));return box}
    const target=coverageWorkTarget(root.dataset.family)
    for(const ref of refs){
      if(target?.kind==='source')box.append(button(String(ref),()=>openTarget(id,[ref])))
      else box.append(el('span',String(ref)+' · '))
    }
    if(target?.kind==='tool'){
      const message=el('small')
      box.append(button('関連ツールを開く',()=>{
        if(!openTool(target.id,workContext?{...workContext,obligationId:id}:null))message.textContent='この環境では関連ツールを開けません。'
      }),message)
    }
    if(count>refs.length)box.append(el('small',' 他 '+(count-refs.length)+' 件'))
    return box
  }
  function table(headers){
    const t=el('table'),h=el('thead'),r=el('tr'),b=el('tbody')
    for(const label of headers){const c=el('th',label);c.style.cssText='position:sticky;top:0;background:var(--panel,Canvas)';r.append(c)}
    h.append(r);t.append(h,b);body.replaceChildren(t);return b
  }
  async function getHistory(){
    const signal=begin();status.textContent='版履歴を取得中…'
    try{
      history=await api('history',{family:root.dataset.family,axis:root.dataset.axis},signal);if(signal.aborted||dead)return
      choices=history.filter(h=>h.family===root.dataset.family&&h.axis===root.dataset.axis&&
        !(h.binding===binding&&h.snapshotId===metricId))
      historySelect.replaceChildren(...choices.map((h,i)=>{const o=el('option',h.snapshotId+' · '+h.denominatorState);o.value=String(i);return o}))
      historySelect.hidden=false;compareButton.textContent='選択版と比較'
      status.textContent=choices.length?'比較元を選択してください。':'同じ指標の比較版がありません。'
    }catch(error){if(!signal.aborted)status.textContent=error.message}
  }
  async function load(){
    const signal=begin();status.textContent='取得中…';next=null;prev.disabled=following.disabled=true
    residualReady=false
    residualIndex=-1
    detail.replaceChildren()
    updateActions()
    try{
      const args=mode==='compare'?{oldBinding:old.binding,oldId:old.snapshotId,newBinding:binding,newId:metricId,offset}:
        mode==='groups'?{snapshotId:metricId,groupIds:[...selectedGroups],offset}:
        {snapshotId:metricId,view,offset,...(group?{group}:{})}
      const data=await api(mode,args,signal)
      if(signal.aborted||dead)return
      next=data.nextOffset;prev.disabled=!offset;following.disabled=next==null
      choose.disabled=mode!=='residual'
      clearGroup.hidden=!group
      if(mode==='groups'){
        status.textContent='選択グループの ID union · '+data.union.members+' 件 / 指標達成 '+data.union.met+
          ' · 承認 '+data.union.approved+' · 除外 '+data.union.excluded+' · グループ間の重複を除外'
        const b=table(['選択','グループ','対象','指標達成','承認','除外','詳細'])
        for(const x of data.items){const r=el('tr'),check=el('input');check.type='checkbox'
          check.dataset.memberId=x.id
          check.checked=selectedGroups.has(x.groupId);check.setAttribute('aria-label',x.groupId+' を集計対象にする')
          check.onchange=()=>{if(check.checked&&selectedGroups.size>=200){check.checked=false;return}
            if(check.checked)selectedGroups.add(x.groupId);else selectedGroups.delete(x.groupId)
            status.textContent='選択を変更しました。集計を更新してください。'}
          cell(r,check);cell(r,x.groupId);cell(r,x.members);cell(r,x.met);cell(r,x.approved);cell(r,x.excluded)
          cell(r,button('詳細',()=>{clearSelection();group=x.groupId;mode='residual';offset=0;load()}));b.append(r)}
        detail.replaceChildren(button('選択グループの集計を更新',()=>load()),button('グループ選択を解除',()=>{
          selectedGroups.clear();load()}))
      }else if(mode==='compare'){
        status.textContent='記録差分 · '+Object.entries(data.counts).map(([k,v])=>k+' '+v).join(' / ')
        const b=table(['ID','差分','比較元','比較先'])
        for(const x of data.items){const r=el('tr');cell(r,x.id);cell(r,x.change)
          cell(r,x.before?JSON.stringify(x.before):'なし');cell(r,x.after?JSON.stringify(x.after):'なし');b.append(r)}
      }else{
        residualReady=data.fresh===true&&!['UNKNOWN','SUPERSEDED'].includes(data.denominatorState)
        if(!residualReady)selected.clear()
        for(const x of data.items)if(x.approved||x.excluded)selected.delete(x.id)
        updateActions()
        root.dataset.family=data.family;root.dataset.axis=data.axis;workContext=data.workContext||null
        status.textContent=data.family+' / '+data.axis+' · '+data.denominatorState+' · '+
          (data.fresh?'入力版一致':'入力版変更あり')+' · 元分母 '+(data.originalDenominator??'不明')+
          ' · 承認 '+data.approved+' · 除外 '+data.excluded+' · 残件 '+(data.remaining??'不明')+
          ' · 表示対象 '+data.filteredCount+(group?' · グループ '+group:'')+
          (data.processed!=null?' · 処理済み '+data.processed:'')+
          (data.approvedOfProcessed!=null?' · 処理済みの承認 '+data.approvedOfProcessed:'')
        if(Array.isArray(data.blockers)&&data.blockers.length){
          const blockers=el('details'),summary=el('summary','分母・集計の阻害要因 ('+data.blockers.length+')')
          blockers.append(summary)
          for(const blocker of data.blockers)blockers.append(el('p',String(blocker)))
          context.append(blockers)
        }
        const b=table(['選択','ID','状態','根拠'])
        for(const x of data.items){const r=el('tr'),check=el('input');check.type='checkbox'
          check.setAttribute('aria-label',x.id+' を選択');check.checked=selected.has(x.id)
          check.disabled=x.approved||x.excluded||!data.fresh||['UNKNOWN','SUPERSEDED'].includes(data.denominatorState)
          check.onchange=()=>{if(check.checked&&selected.size>=200){check.checked=false;status.textContent='選択は200件までです。';return}
            // A preview belongs to the exact selected set at request time.
            controller?.abort();detail.replaceChildren()
            if(check.checked)selected.add(x.id);else selected.delete(x.id);updateActions()}
          const target=button(x.id,()=>hasGeneratedCell()?showGeneratedCell(x.id):openTarget(x.id,x.refs))
          if(!x.approved&&!x.excluded)target.dataset.residualTarget=''
          cell(r,check);cell(r,target)
          cell(r,JSON.stringify(x.states));cell(r,references(x.id,x.refs,x.refCount));b.append(r)
        }
        updateActions()
      }
    }catch(error){if(!signal.aborted)status.textContent=error.message+' · 再取得できます。'}
  }
  async function preview(){
    if(!residualReady||mode!=='residual'||!selected.size)return
    const signal=begin();detail.replaceChildren(el('p','プレビュー取得中…'))
    try{
      const data=await api('preview',{snapshotId:metricId,ids:[...selected]},signal)
      if(signal.aborted||dead)return
      detail.replaceChildren(el('h4','再処理候補 · 未実行'),el('p','実行・承認は行いません。'))
      for(const x of data.targets){
        const item=el('p')
        item.append(el('strong',x.id+' · '),references(x.id,x.refs,x.refCount))
        detail.append(item)
      }
      for(const x of data.skipped)detail.append(el('p',x.id+' · 対象外 '+x.reason))
      if(data.targets.length){
        const form=el('section'), owner=el('input'), reason=el('input'), plan=el('pre')
        owner.placeholder='担当者';owner.setAttribute('aria-label','再処理担当者')
        reason.placeholder='再処理理由';reason.setAttribute('aria-label','再処理理由')
        const ids=data.targets.map(x=>x.id)
        let proposal=null
        const confirm=button('割当を記録',async()=>{
          if(!proposal)return
          confirm.disabled=true
          try{
            const result=await api('assign',{...proposal.payload,previewDigest:proposal.digest})
            if(dead||!form.isConnected)return
            plan.textContent='割当 '+result.requestId+' · 実行未開始 · 承認未適用'
            proposal=null
          }catch(error){plan.textContent=error.message;confirm.disabled=false}
        });confirm.disabled=true
        const invalidate=()=>{proposal=null;confirm.disabled=true;plan.textContent=''}
        owner.oninput=reason.oninput=invalidate
        const prepare=button('割当内容を確認',async()=>{
          invalidate()
          const payload={snapshotId:metricId,ids,assignee:owner.value.trim(),reason:reason.value.trim()}
          try{
            const r=await api('assignment-preview',payload,signal)
            if(signal.aborted||dead||!form.isConnected||payload.assignee!==owner.value.trim()||payload.reason!==reason.value.trim())return
            proposal={payload,digest:r.previewDigest};plan.textContent=JSON.stringify(r.plan,null,2);confirm.disabled=false
          }catch(error){if(!signal.aborted)plan.textContent=error.message}
        })
        form.append(el('h4','再処理の割当'),owner,reason,prepare,plan,confirm);detail.append(form)
      }
    }catch(error){if(!signal.aborted)detail.replaceChildren(el('p',error.message))}
  }
  const retry=button('再取得',()=>load());controls.append(retry)
  load()
  return {dispose(){dead=true;controller?.abort();downloadController?.abort();root.remove()}}
}
