// Navigation opens existing workbenches against the current selection. A link
// or an available control never represents a review or execution result.
export const TASKS = Object.freeze([
  ['GUI-009','要求抽出',[['原文棚卸し','source-inventory-open'],['抽出タスク','ai-planner-open'],['原文カバレッジ','source-coverage-open']]],
  ['GUI-010','仕様漏れ探索',[['決定表','decision-preview-open'],['原子要求','atomic-review-open'],['人間レビュー','human-review-open']]],
  ['GUI-011','動作探索',[['動作組合せ','interaction-preview-open'],['タイミング','timing-chart-open'],['形式検査','formal-verification-open']]],
  ['GUI-012','RTL確認',[['仕様とRTL','rtl'],['意味レビュー','rtl-semantic-review-open'],['関連原文','source']]],
  ['GUI-013','検証計画',[['検証計画','verification-plan-open'],['選択パタン','pattern'],['網羅性','coverage-dashboard-open']]],
  ['GUI-014','検証実装',[['選択パタン','pattern'],['検証実装の根拠','verification-sources-open'],['UVM構造','uvm-structure-open']]],
  ['GUI-015','検証結果',[['FAIL原因解析','failure-analysis-open'],['波形','waveform-open'],['選択パタン','pattern']]],
  ['GUI-016','変更影響',[['版の比較','diff-open'],['ECO再検証','eco-review-open'],['原文','source']]],
  ['GUI-017','網羅性管理',[['網羅性ダッシュボード','coverage-dashboard-open'],['原文カバレッジ','source-coverage-open'],['選択パタン','pattern']]],
  ['GUI-018','形式検査',[['形式検証','formal-verification-open'],['タイミング','timing-chart-open'],['原文','source']]]
])

export function taskSelection(context, patternId){
  if(!context?.requirementId||!context.snapshotId||!context.profileId)return null
  const patterns=(context.patterns||[]).filter(p=>p&&typeof p.id==='string')
  const pattern=patterns.find(p=>p.id===patternId)||null
  return {context,patterns,pattern}
}

export function mountTaskWorkEvidence(host,{request,openTool,jumpSource}){
  const doc=host.ownerDocument,root=doc.createElement('section')
  const css=doc.createElement('link');css.rel='stylesheet';css.href=new URL('./task-work-evidence.css',import.meta.url).href;doc.head.append(css)
  root.className='task-work-evidence'
  root.setAttribute('aria-label','作業別の比較と根拠')
  root.innerHTML=`<header><strong>作業別の比較と根拠</strong></header>
    <p data-owner role="status"></p><label>作業 <select data-task></select></label>
    <div class="task-evidence-columns"><section><strong>仕様原文</strong><p data-statement></p>
      <pre data-excerpt></pre><button type="button" data-source>原文へ</button></section>
    <section><strong>関連する検証パタン</strong><label>パタン <select data-pattern></select></label>
      <label>チェックポイント <select data-checkpoint></select></label>
      <div data-pattern-detail></div><div data-inventory></div></section></div><nav data-actions aria-label="既存の作業画面"></nav>
    <p data-status role="status"></p><small>関連情報は登録内容です。意味一致、承認、実行結果は各画面で確認してください。全体画面は選択要求に限定されない場合があります。</small>`
  host.append(root)
  const $=name=>root.querySelector('[data-'+name+']')
  const node=(tag,text)=>{const n=doc.createElement(tag);n.textContent=text;return n}
  TASKS.forEach(([id,label])=>{const o=node('option',id+' · '+label);o.value=id;$('task').append(o)})
  let context=null,patternId=null,checkpointId=null,controller=null,serial=0
  function stop(){controller?.abort();controller=null;serial++}
  function draw(){
    stop();const selection=taskSelection(context,patternId),anchor=context?.anchors?.[0]
    $('owner').textContent=selection?`${context.requirementId} · ${context.snapshotId} · ${context.profileId}`:'要求未選択'
    $('statement').textContent=context?.statement||'要求本文は未取得です。'
    $('pattern').replaceChildren();const empty=node('option','未選択');empty.value='';$('pattern').append(empty)
    for(const p of selection?.patterns||[]){const o=node('option',p.id+' · '+(p.title||''));o.value=p.id;$('pattern').append(o)}
    $('pattern').value=selection?.pattern?.id||''
    const p=selection?.pattern, checkpoints=Array.isArray(p?.expected)?p.expected.slice(0,256):[]
    const cp=checkpoints.find(c=>c.id===checkpointId)||null
    $('checkpoint').replaceChildren();const noCp=node('option','未選択');noCp.value='';$('checkpoint').append(noCp)
    for(const c of checkpoints){const o=node('option',c.id);o.value=c.id;$('checkpoint').append(o)}
    $('checkpoint').value=cp?.id||''
    const detail=$('pattern-detail');detail.replaceChildren(node('p',p?`${p.id} · ${p.title||''} · ${p.method||'方法未記録'}`:'関連パタンを選択してください。'))
    if(cp){
      for(const [label,value] of [['期待値',cp.expected],['観測時点',cp.timing],['観測対象',cp.observables],['刺激参照',cp.stimulusRef]])
        detail.append(node('p',label+' · '+(Array.isArray(value)?value.join(', '):value??'未記録')))
    }
    $('inventory').replaceChildren()
    $('source').disabled=!anchor?.span;$('source').onclick=()=>{if(anchor&&context)jumpSource(anchor,context)}
    $('actions').replaceChildren();$('status').textContent=''
    const task=TASKS.find(t=>t[0]===$('task').value)||TASKS[0]
    for(const [label,tool] of task[2]){
      const b=node('button',label);b.type='button';b.disabled=!selection||(tool==='pattern'&&!p)||(tool==='verification-sources-open'&&!p)||(tool==='source'&&!anchor)
      b.onclick=async()=>{
        if(!context)return
        const owner=context;b.disabled=true;$('status').textContent='開いています…'
        try{const opened=tool==='source'?(jumpSource(anchor,owner),true):await openTool(tool,owner,p,cp)
          if(context===owner)$('status').textContent=opened===false?'この作業画面は利用できません。':''
        }catch(error){if(context===owner)$('status').textContent=error.message}
        finally{if(context===owner)b.disabled=false}
      }
      $('actions').append(b)
    }
    const active=controller=new AbortController(),ticket=serial
    if(p&&['GUI-013','GUI-014','GUI-015'].includes(task[0])){
      const q=new URLSearchParams({snapshot:context.snapshotId,pattern:p.id,offset:'0'})
      $('inventory').textContent='検証実装の関連を取得中…'
      Promise.resolve(request('/api/v1/verification-source-inventory?'+q,{signal:active.signal,
        headers:{'X-SAEL-Session':context.session||''}})).then(async r=>{
        const data=await r.json()
        if(!r.ok||data.snapshotId!==context.snapshotId||data.data?.profileId!==context.profileId||data.data?.patternId!==p.id)
          throw Error('検証実装の版または profile を確認できません。')
        if(active.signal.aborted||ticket!==serial)return
        const inventory=$('inventory');inventory.replaceChildren(node('p','登録関連 '+data.data.total+' 件'))
        for(const item of (data.data.items||[]).slice(0,10))
          inventory.append(node('p',[item.traceId,item.checkpointId,item.path||item.artifactId,item.reviewState].filter(Boolean).join(' · ')))
        if(data.data.total>10)inventory.append(node('small','続きは検証実装の根拠画面で確認してください。'))
      }).catch(error=>{if(!active.signal.aborted&&ticket===serial)$('inventory').textContent=error.message})
    }
    $('excerpt').textContent=anchor?.span?'取得中…':'版固定の原文範囲は未登録です。'
    if(!anchor?.span||!anchor.artifact||!anchor.hash)return
    const s=anchor.span, path=[anchor.artifact,anchor.hash,s.startLine,s.startColumn,Math.min(s.endLine,s.startLine+7),
      s.endLine<=s.startLine+7?s.endColumn:1].map(encodeURIComponent).join('/')
    Promise.resolve(request('/api/range/'+path,{signal:active.signal})).then(async r=>{
      if(!r.ok)throw Error('原文を取得できません。版を確認してください。')
      const data=await r.json();if(!active.signal.aborted&&ticket===serial)$('excerpt').textContent=data.text??'原文は未取得です。'
    }).catch(error=>{if(!active.signal.aborted&&ticket===serial)$('excerpt').textContent=error.message})
  }
  $('task').onchange=draw
  $('pattern').onchange=()=>{patternId=$('pattern').value;checkpointId=null;draw()}
  $('checkpoint').onchange=()=>{checkpointId=$('checkpoint').value;draw()}
  draw()
  return {update(next){context=next;patternId=null;checkpointId=null;draw()},stop,destroy(){stop();root.remove();css.remove()}}
}
