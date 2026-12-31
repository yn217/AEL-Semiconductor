import {mountComparisonLayout} from '../features/workflow/comparison-layout.mjs'

// Guided SEC-028 inspection. All decisions remain explicit, server-validated actions.
export function mountChangeImpactPanel(container,request,{openRetry=()=>{}}={}){
  const panel=document.createElement('details')
  panel.innerHTML=`<summary>変更影響の確認</summary>
    <p>実行台帳の対象タスク・担当・理由を使用します。独立審査と適用は試算後に記録します。</p>
    <label>旧世代 <input data-generation type="number" min="1" value="1"></label>
    <button data-history>履歴</button> <button data-build>差分計画を作成</button>
    <label>計画 <select data-plans></select></label> <button data-open>計画を開く</button>
    <p data-status role="status"></p><div data-progress></div>
    <fieldset><legend>変更分析の網羅性</legend><p data-coverage></p>
      <button data-unanalyzed>未分析を確認</button> <button data-unapproved>未承認を確認</button>
      <button data-coverage-next disabled>次のページ</button><div data-coverage-list></div>
    </fieldset>
    <button data-step disabled>依存探索を進める</button> <button data-finalize disabled>影響を集計</button>
    <button data-mode-changes>原文差分</button> <button data-mode-impact>影響一覧</button>
    <button data-mode-requeue disabled>再投入 manifest</button>
    <button data-open-retry disabled>現行 Pass との対応を Retry Workbench で確認</button>
    <fieldset data-filters hidden><legend>影響フィルタ</legend>
      <label>分類 <select data-classification><option value="">すべて</option><option>DIRECT_CHANGED</option>
        <option>INDIRECT_IMPACT</option><option>POTENTIAL_IMPACT</option><option>UNCHANGED_PROVEN</option><option>UNRESOLVED</option></select></label>
      <label>状態 <select data-impact-state><option value="">すべて</option><option>PENDING</option><option>RESOLVED</option><option>SUPERSEDED</option></select></label>
    </fieldset>
    <nav><button data-prev disabled>前</button> <span data-position></span> <button data-next disabled>次</button></nav>
    <div data-rows style="max-height:18rem;overflow:auto"></div>
    <div data-compare>
      <section><strong data-old-label>旧版</strong><pre data-before style="white-space:pre-wrap;max-height:20rem;overflow:auto"></pre></section>
      <section><strong data-new-label>新版</strong><pre data-after style="white-space:pre-wrap;max-height:20rem;overflow:auto"></pre></section>
    </div>
    <pre data-detail style="white-space:pre-wrap"></pre>
    <fieldset data-path-box hidden><legend>依存経路</legend>
      <p data-path-status role="status"></p><button data-path-back disabled>経路を戻る</button>
      <button data-path-next disabled>別の直前依存を表示</button>
      <div data-path-list></div>
      <button data-component>現在ノードの循環グループを確認</button>
      <button data-component-next disabled>グループの次ページ</button>
      <p data-component-status role="status"></p><div data-component-list></div>
    </fieldset>
    <fieldset data-resolution disabled><legend>選択した影響の対応</legend>
      <label>判断 <select data-decision><option value="REANALYZED">再解析済み</option>
        <option value="SUPERSEDED">旧証跡を置換</option><option value="NO_IMPACT_REVIEWED">影響なしを確認</option></select></label>
      <label>現行原文の根拠 JSON <textarea data-evidence rows="4" placeholder='[{"id":"EV-1","occurrenceId":"…","start":0,"quote":"…"}]'></textarea></label>
      <button data-propose>対応案を試算</button>
      <button data-resolutions>対応案の履歴</button> <button data-res-prev disabled>前</button> <button data-res-next disabled>次</button>
      <div data-res-list></div>
      <label>独立審査する対応案 ID <input data-res-id></label> <button data-res-review>審査を試算</button>
    </fieldset>
    <button data-review disabled>独立審査の試算</button> <button data-apply disabled>適用の試算</button>
    <pre data-preview style="white-space:pre-wrap"></pre><button data-confirm disabled>試算内容を確認して記録</button>`
  container.before(panel)
  const el=k=>panel.querySelector('[data-'+k+']')
  const compare=el('compare')
  mountComparisonLayout(document,compare,[compare.children[0],compare.children[1]])
  let plan='',state='',offset=0,items=[],nextOffset=null,preview=null,mode='changes',busy=false
  let selected=null,resOffset=0,resNext=null
  let pathHistory=[],pathNode=null,pathNext=null,pathRows=[]
  let componentNext=null,coverageKind=null,coverageNext=null
  const message=s=>{el('status').textContent=s}
  function invalidate(){preview=null;el('confirm').disabled=true;el('preview').textContent=''}
  function clearSelection(){selected=null;resOffset=0;resNext=null;pathHistory=[];pathNode=null;pathNext=null;pathRows=[]
    clearComponent();el('path-box').hidden=true;el('res-list').replaceChildren();el('res-id').value='';el('evidence').value='';el('resolution').disabled=true}
  function clearComponent(){componentNext=null;el('component-status').textContent='';el('component-list').replaceChildren()}
  function selectPlan(id){plan=id;state='';mode='changes';offset=0;items=[];nextOffset=null
    coverageKind=null;coverageNext=null;el('coverage').textContent='';el('coverage-list').replaceChildren()
    clearSelection();invalidate();el('detail').textContent='';el('rows').replaceChildren()}
  function controls(){
    el('step').disabled=busy||state!=='IMPACT_ANALYSIS'
    el('finalize').disabled=busy||state!=='FINALIZING'
    el('review').disabled=busy||state!=='REVIEW_PENDING'
    el('apply').disabled=busy||state!=='APPROVED'
    el('mode-requeue').disabled=busy||state!=='APPLIED'
    el('open-retry').disabled=busy||state!=='APPLIED'
    el('prev').disabled=busy||offset===0
    el('next').disabled=busy||nextOffset==null
    el('confirm').disabled=busy||!preview
    el('resolution').disabled=busy||state!=='APPLIED'||!selected||selected.state!=='PENDING'
    el('res-prev').disabled=busy||resOffset===0
    el('res-next').disabled=busy||resNext==null
    el('path-back').disabled=busy||!pathHistory.length
    el('path-next').disabled=busy||pathNext==null
    el('component').disabled=busy||!pathNode
    el('component-next').disabled=busy||componentNext==null
    el('unanalyzed').disabled=el('unapproved').disabled=busy||!plan
    el('coverage-next').disabled=busy||coverageNext==null
  }
  async function run(fn){
    if(busy)return
    busy=true;controls()
    try{await fn()}catch(e){message(e.message)}finally{busy=false;controls()}
  }
  const call=(op,p={})=>request('change-'+op,{...p,planId:plan||undefined})
  async function showPath(node,offset=0){
    const r=await call('path',{targetRef:node,offset})
    if(pathNode!==node)clearComponent()
    pathNode=node;pathNext=r.nextOffset;el('path-box').hidden=false
    if(offset===0)pathRows=[]
    pathRows.push(...r.alternatives||[])
    el('path-status').textContent=r.reached
      ?node+' · 深さ '+r.depth+' · 起点 '+r.root+
        (r.rootChange?' · 依存変更 '+(r.rootChange.side==='OLD'?'旧版':'新版'):'')+' · 直前依存 '+r.alternativeCount+
        (r.processed?'':' · 未処理')
      :node+' · 探索経路なし'
    const list=el('path-list');list.replaceChildren()
    for(const edge of pathRows){
      const b=document.createElement('button');b.textContent=edge.node+' · '+edge.edge
      b.onclick=()=>run(async()=>{const previous=pathNode;await showPath(edge.node);pathHistory.push(previous)})
      list.append(b)
    }
  }
  async function showCoverage(kind,offset=0){
    const r=await call('coverage-page',{kind,offset})
    coverageKind=kind;coverageNext=r.nextOffset
    const list=el('coverage-list');list.replaceChildren()
    if(!r.items.length)list.textContent='対象なし'
    for(const item of r.items){
      const b=document.createElement('button');b.textContent=item.sourceId+' · '+item.state
      b.onclick=()=>run(async()=>{
        const d=await call('detail',{sourceId:item.sourceId})
        for(const side of ['before','after'])el(side).textContent=d.change[side].map(x=>
          x.occurrenceId+' · '+x.locator+'\n'+(x.text??'原文取得不可')).join('\n\n')
        el('detail').textContent=JSON.stringify(d.change.kinds,null,2)
      });list.append(b)
    }
  }
  async function showComponent(offset=0){
    const node=pathNode
    if(!node)return
    const r=await call('component',{targetRef:node,offset})
    componentNext=r.nextOffset
    el('component-status').textContent=r.status==='COMPLETE'
      ?'探索グラフ · '+(r.cyclic?'循環あり':'循環なし')+' · '+r.memberCount+' ノード'
      :r.status==='FRONTIER_LIMIT'?'探索上限に到達しました。グループは未確定です。':'対象を解決できません。'
    const list=el('component-list');if(offset===0)list.replaceChildren()
    for(const member of r.members||[]){
      const b=document.createElement('button');b.textContent=member
      b.onclick=()=>run(async()=>{const previous=pathNode;await showPath(member);pathHistory.push(previous)})
      list.append(b)
    }
  }
  async function show(){
    clearSelection()
    coverageKind=null;coverageNext=null;el('coverage-list').replaceChildren()
    const summary=await call('summary')
    state=summary.state;el('old-label').textContent='旧版 '+(summary.oldSnapshot||'').slice(0,12)
    const c=summary.changeCoverage
    if(c){
      const rate=v=>v==null?'—':(v*100).toFixed(1)+'%'
      el('coverage').textContent='変更 '+c.expected+' · 分析 '+c.analyzed+' ('+rate(c.analysisRate)+')'
        +' · 計画承認 '+c.approved+' ('+rate(c.approvalRate)+')'
        +(c.analysisComplete?'':' · 分析途中')
    }
    el('new-label').textContent='新版 '+(summary.newSnapshot||'').slice(0,12)
    el('progress').textContent='状態 '+state+' · 未探索 '+summary.frontier+' · 分類 '+JSON.stringify(summary.changes)+
      ' · 依存変更起点 '+(summary.graphChangedPoints??'不明')+' · 依存graphの完全性は未証明'
    el('filters').hidden=mode!=='impact'
    const filters=mode==='impact'?{classification:el('classification').value||null,state:el('impact-state').value||null}:{}
    const page=await call(mode==='changes'?'page':mode==='requeue'?'requeue':'impact-page',{offset,...filters});items=page.items;nextOffset=page.nextOffset
    if(mode==='requeue')el('progress').textContent+=' · 再投入 '+page.counts.reanalyze+' · 継承確認 '+page.counts.verifyReuse+
      ' · 依存レビュー '+page.counts.dependencyReview+' · 未解決 '+page.counts.unresolved+' · SEC-027 の Pass 割当が必要'
    el('position').textContent=items.length?`${offset+1}–${offset+items.length}`:'対象なし'
    const rows=el('rows');rows.replaceChildren()
    for(const item of items){
      const b=document.createElement('button');b.textContent=mode==='changes'?[item.sourceId,item.state].join(' · '):mode==='requeue'?
        [item.targetRef,item.kind,item.action].join(' · '):
        [item.targetRef,item.classification,item.action,item.state].join(' · ')
      b.onclick=()=>run(async()=>{
        for(const row of rows.querySelectorAll('button'))row.removeAttribute('aria-current')
        b.setAttribute('aria-current','true')
        clearSelection();invalidate()
        if(mode==='impact'){selected=item;controls()
          await showPath(item.targetRef)
        }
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
  async function resolutions(){
    if(!selected)throw Error('影響を選択してください。')
    const r=await call('resolution-page',{targetRef:selected.id,offset:resOffset})
    resNext=r.nextOffset;const list=el('res-list');list.replaceChildren()
    for(const row of r.items){
      const b=document.createElement('button');b.textContent=[row.id.slice(0,12),row.author,row.reviewer||'審査待ち',row.resolution.decision].join(' · ')
      b.onclick=()=>{invalidate();el('res-id').value=row.id;el('detail').textContent=JSON.stringify(row,null,2)}
      list.append(b)
    }
    if(!r.items.length)list.textContent='対応案なし'
  }
  async function stage(op,payload={},saveOp=op){
    invalidate();const r=await call(op+'-preview',payload)
    preview={op:saveOp,payload,digest:r.previewDigest,plan}
    el('preview').textContent=JSON.stringify(r,null,2);message('試算内容を確認してください。')
  }
  async function history(){
    const r=await request('change-history',{})
    el('plans').replaceChildren()
    for(const p of r.plans){const option=document.createElement('option');option.value=p.id;option.textContent=p.id.slice(0,12)+' · '+p.state;el('plans').append(option)}
    message('履歴 '+r.plans.length+' 件')
  }
  el('history').onclick=()=>run(history)
  el('unanalyzed').onclick=()=>run(()=>showCoverage('UNANALYZED'))
  el('unapproved').onclick=()=>run(()=>showCoverage('UNAPPROVED'))
  el('coverage-next').onclick=()=>run(async()=>{if(coverageNext!=null)await showCoverage(coverageKind,coverageNext)})
  el('path-back').onclick=()=>run(async()=>{if(pathHistory.length)await showPath(pathHistory.pop())})
  el('path-next').onclick=()=>run(async()=>{if(pathNext!=null)await showPath(pathNode,pathNext)})
  el('component').onclick=()=>run(async()=>{await showComponent()})
  el('component-next').onclick=()=>run(async()=>{if(componentNext!=null)await showComponent(componentNext)})
  el('build').onclick=()=>run(async()=>{
    const oldGeneration=Number(el('generation').value)
    if(!Number.isSafeInteger(oldGeneration)||oldGeneration<1)throw Error('旧世代を指定してください。')
    selectPlan('');const r=await call('build',{oldGeneration});selectPlan(r.planId);await show()
  })
  el('open').onclick=()=>run(async()=>{if(!el('plans').value)throw Error('計画を選択してください。');selectPlan(el('plans').value);await show()})
  for(const [key,value] of [['mode-changes','changes'],['mode-impact','impact'],['mode-requeue','requeue']])el(key).onclick=()=>run(async()=>{
    if(!plan)throw Error('計画を開いてください。')
    mode=value;offset=0;el('before').textContent=el('after').textContent=el('detail').textContent='';await show()
  })
  el('open-retry').onclick=()=>run(async()=>{
    if(!plan||state!=='APPLIED')throw Error('適用済みの変更計画を選択してください。')
    await openRetry(plan)
    message('Retry Workbench に変更計画を引き継ぎました。対応は試算結果で確認してください。')
  })
  for(const key of ['classification','impact-state'])el(key).onchange=()=>run(async()=>{offset=0;invalidate();await show()})
  for(const op of ['step','finalize'])el(op).onclick=()=>run(async()=>{
    invalidate();const r=await call(op,{limit:200});state=r.state;await show()
  })
  for(const [key,delta] of [['prev',-50],['next',50]])el(key).onclick=()=>run(async()=>{
    offset=delta>0?nextOffset:Math.max(0,offset+delta);if(offset!=null)await show()
  })
  for(const op of ['review','apply'])el(op).onclick=()=>run(async()=>{
    await stage(op)
  })
  for(const key of ['decision','evidence','res-id'])el(key).oninput=invalidate
  el('propose').onclick=()=>run(async()=>{
    const evidence=JSON.parse(el('evidence').value)
    if(!selected||!Array.isArray(evidence)||!evidence.length)throw Error('現行原文の根拠を指定してください。')
    await stage('resolution',{targetRef:selected.id,decision:el('decision').value,evidence},'resolution-save')
  })
  el('res-review').onclick=()=>run(async()=>{
    if(!selected||!el('res-id').value.trim())throw Error('対応案 ID を指定してください。')
    await stage('resolution-review',{targetRef:selected.id,resolutionId:el('res-id').value.trim()},'resolution-review')
  })
  el('resolutions').onclick=()=>run(async()=>{resOffset=0;await resolutions()})
  for(const [key,delta] of [['res-prev',-50],['res-next',50]])el(key).onclick=()=>run(async()=>{
    resOffset=delta>0?resNext:Math.max(0,resOffset+delta);if(resOffset!=null)await resolutions()
  })
  el('confirm').onclick=()=>run(async()=>{
    const p=preview;if(!p||p.plan!==plan||!p.digest)throw Error('試算をやり直してください。')
    const result=await call(p.op,{...p.payload,previewDigest:p.digest});invalidate();await show()
    if(result.resolutionId)message('対応案 '+result.resolutionId+' · '+(result.state||'保存'))
  })
  controls();return panel
}
