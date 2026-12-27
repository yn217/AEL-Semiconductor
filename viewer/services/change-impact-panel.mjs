// Guided SEC-028 inspection. All decisions remain explicit, server-validated actions.
export function mountChangeImpactPanel(container,request){
  const panel=document.createElement('details')
  panel.innerHTML=`<summary>変更影響の確認</summary>
    <p>実行台帳の対象タスク・担当・理由を使用します。独立審査と適用は試算後に記録します。</p>
    <label>旧世代 <input data-generation type="number" min="1" value="1"></label>
    <button data-history>履歴</button> <button data-build>差分計画を作成</button>
    <label>計画 <select data-plans></select></label> <button data-open>計画を開く</button>
    <p data-status role="status"></p><div data-progress></div>
    <button data-step disabled>依存探索を進める</button> <button data-finalize disabled>影響を集計</button>
    <button data-mode-changes>原文差分</button> <button data-mode-impact>影響一覧</button>
    <nav><button data-prev disabled>前</button> <span data-position></span> <button data-next disabled>次</button></nav>
    <div data-rows style="max-height:18rem;overflow:auto"></div>
    <div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:.6rem">
      <section><strong data-old-label>旧版</strong><pre data-before style="white-space:pre-wrap;max-height:20rem;overflow:auto"></pre></section>
      <section><strong data-new-label>新版</strong><pre data-after style="white-space:pre-wrap;max-height:20rem;overflow:auto"></pre></section>
    </div>
    <pre data-detail style="white-space:pre-wrap"></pre>
    <button data-review disabled>独立審査の試算</button> <button data-apply disabled>適用の試算</button>
    <pre data-preview style="white-space:pre-wrap"></pre><button data-confirm disabled>試算内容を確認して記録</button>`
  container.before(panel)
  const el=k=>panel.querySelector('[data-'+k+']')
  let plan='',state='',offset=0,items=[],nextOffset=null,preview=null,mode='changes',busy=false
  const message=s=>{el('status').textContent=s}
  function invalidate(){preview=null;el('confirm').disabled=true;el('preview').textContent=''}
  function selectPlan(id){plan=id;state='';offset=0;items=[];nextOffset=null;invalidate();el('detail').textContent='';el('rows').replaceChildren()}
  function controls(){
    el('step').disabled=busy||state!=='IMPACT_ANALYSIS'
    el('finalize').disabled=busy||state!=='FINALIZING'
    el('review').disabled=busy||state!=='REVIEW_PENDING'
    el('apply').disabled=busy||state!=='APPROVED'
    el('prev').disabled=busy||offset===0
    el('next').disabled=busy||nextOffset==null
    el('confirm').disabled=busy||!preview
  }
  async function run(fn){
    if(busy)return
    busy=true;controls()
    try{await fn()}catch(e){message(e.message)}finally{busy=false;controls()}
  }
  const call=(op,p={})=>request('change-'+op,{...p,planId:plan||undefined})
  async function show(){
    const summary=await call('summary')
    state=summary.state;el('old-label').textContent='旧版 '+(summary.oldSnapshot||'').slice(0,12)
    el('new-label').textContent='新版 '+(summary.newSnapshot||'').slice(0,12)
    el('progress').textContent='状態 '+state+' · 未探索 '+summary.frontier+' · 分類 '+JSON.stringify(summary.changes)+
      ' · 依存graphの完全性は未証明'
    const page=await call(mode==='changes'?'page':'impact-page',{offset});items=page.items;nextOffset=page.nextOffset
    el('position').textContent=items.length?`${offset+1}–${offset+items.length}`:'対象なし'
    const rows=el('rows');rows.replaceChildren()
    for(const item of items){
      const b=document.createElement('button');b.textContent=mode==='changes'?[item.sourceId,item.state].join(' · '):
        [item.targetRef,item.classification,item.action,item.state].join(' · ')
      b.onclick=()=>run(async()=>{
        el('detail').textContent=JSON.stringify(item,null,2)
        for(const side of ['before','after'])el(side).textContent=''
        if(mode==='changes'){
          const d=await call('detail',{sourceId:item.sourceId})
          for(const side of ['before','after'])el(side).textContent=d.change[side].map(x=>
            `${x.occurrenceId} · ${x.locator}\n${x.text??'原文取得不可'}${x.truncated?'\n[表示上限]':''}`).join('\n\n')
          el('detail').textContent=JSON.stringify(d.change.kinds,null,2)
        }
      });rows.append(b)
    }
    message('計画 '+plan)
  }
  async function history(){
    const r=await request('change-history',{})
    el('plans').replaceChildren()
    for(const p of r.plans){const option=document.createElement('option');option.value=p.id;option.textContent=p.id.slice(0,12)+' · '+p.state;el('plans').append(option)}
    message('履歴 '+r.plans.length+' 件')
  }
  el('history').onclick=()=>run(history)
  el('build').onclick=()=>run(async()=>{
    const oldGeneration=Number(el('generation').value)
    if(!Number.isSafeInteger(oldGeneration)||oldGeneration<1)throw Error('旧世代を指定してください。')
    selectPlan('');const r=await call('build',{oldGeneration});selectPlan(r.planId);await show()
  })
  el('open').onclick=()=>run(async()=>{if(!el('plans').value)throw Error('計画を選択してください。');selectPlan(el('plans').value);await show()})
  for(const [key,value] of [['mode-changes','changes'],['mode-impact','impact']])el(key).onclick=()=>run(async()=>{
    if(!plan)throw Error('計画を開いてください。')
    mode=value;offset=0;el('before').textContent=el('after').textContent=el('detail').textContent='';await show()
  })
  for(const op of ['step','finalize'])el(op).onclick=()=>run(async()=>{
    invalidate();const r=await call(op,{limit:200});state=r.state;await show()
  })
  for(const [key,delta] of [['prev',-50],['next',50]])el(key).onclick=()=>run(async()=>{
    offset=delta>0?nextOffset:Math.max(0,offset+delta);if(offset!=null)await show()
  })
  for(const op of ['review','apply'])el(op).onclick=()=>run(async()=>{
    invalidate();const r=await call(op+'-preview');preview={op,digest:r.previewDigest,plan};
    el('preview').textContent=JSON.stringify(r,null,2);message('試算内容を確認してください。')
  })
  el('confirm').onclick=()=>run(async()=>{
    const p=preview;if(!p||p.plan!==plan||!p.digest)throw Error('試算をやり直してください。')
    await call(p.op,{previewDigest:p.digest});invalidate();await show()
  })
  controls();return panel
}
