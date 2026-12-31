import {mountComparisonLayout} from '../workflow/comparison-layout.mjs'

// View model for docs/60 §9.3: formal counterexample, assumptions, property and result side by side.
// Formal (solver) steps and simulated waveform samples are kept in separate lanes and never merged.
// Interpret only the solver's recorded interpretation, with its model scope.
export function formalResultSummary(result,obligation={}){
  const labels={
    MODEL_SATISFIABLE:'モデル内で充足可能',MODEL_UNSATISFIABLE:'モデル内で充足不能',
    OVERLAP_CANDIDATE:'重複候補あり',NO_OVERLAP_IN_MODEL:'モデル内で重複なし',
    DIFFERENCE_OR_GAP_CANDIDATE:'差分・不足の候補あり',NO_DIFFERENCE_IN_MODEL:'モデル内で差分なし',
    MODEL_COUNTEREXAMPLE:'モデル反例あり',NO_COUNTEREXAMPLE_AT_BOUND:'指定深さで反例なし',TARGET_NOT_REACHED_AT_BOUND:'指定深さで対象に未到達',NO_COUNTEREXAMPLE_WITHIN_BOUND:'指定 bound 内で反例なし',
    BOUNDED_TARGET_REACHED:'指定 bound 内で対象に到達',TARGET_NOT_REACHED_WITHIN_BOUND:'指定 bound 内で対象に未到達',
    BOUNDED_QUERY_WITNESS:'指定 bound 内で検査式の充足例あり',BOUNDED_QUERY_UNSAT:'指定 bound 内で検査式は充足不能',
    MODEL_DIFFERENCE:'モデル内で差分あり',EQUIVALENT_IN_MODEL:'対象モデル内で等価',
    UNCOVERED_CONDITION_CANDIDATE:'未被覆条件の候補',NO_GAP_IN_MODEL:'モデル内で未被覆条件なし',
    EFFECT_CONFLICT_CANDIDATE:'効果競合の候補',NO_EFFECT_CONFLICT_IN_MODEL:'モデル内で効果競合なし',
    IMPLICATION_HOLDS_IN_MODEL:'対象モデル内で含意成立',FORBIDDEN_STATE_CANDIDATE:'禁止状態の候補',
    NO_FORBIDDEN_STATE_IN_MODEL:'モデル内で禁止状態なし',BOUNDARY_CANDIDATE:'境界違反の候補',
    NO_BOUNDARY_VIOLATION_IN_MODEL:'モデル内で境界違反なし',OVERFLOW_CANDIDATE:'オーバーフロー候補',
    NO_OVERFLOW_IN_MODEL:'モデル内でオーバーフローなし',NO_VIOLATION_IN_MODEL:'モデル内で違反なし',
    LATENCY_CANDIDATE:'遅延違反の候補',NO_LATENCY_VIOLATION_IN_MODEL:'モデル内で遅延違反なし',
    UNDECIDED:'未判定'
  }
  const meaning=labels[result?.interpretation]||'意味は未判定です'
  const scope=obligation.mode==='BMC'?'BMC · bound '+(obligation.bound??'不明')+' · '+(obligation.checkScope==='FINAL'?'最終深さ':'全接頭辞'):'静的モデル'
  const usageLabels={
    UNDECIDED:'適用未判定',MODEL_ONLY:'モデル内の結果のみ',WHAT_IF_UNAPPROVED:'仮定変更の未承認比較・証明への適用不可',
    DECLARED_PROOF_CANDIDATE:'宣言された変換に基づく証明候補',
    DECLARED_WITNESS_CANDIDATE:'宣言された変換に基づく充足例候補',
    NEEDS_SOURCE_REPLAY:'原文での再評価が必要',
    TRANSLATION_REVIEW_REQUIRED:'変換の確認が必要'
  }
  const applicability=usageLabels[result?.applicability?.usage]||'変換の適用性は未確認'
  return {meaning,scope,applicability,status:result?.result||'NOT_RUN'}
}

export function sensitivityComparison(report,obligation={}){
  const original=formalResultSummary(report.original,obligation)
  const without=formalResultSummary(report.without,obligation)
  return {assumption:report.removedAssumption||'不明',scope:original.scope,
    original,without,changed:original.status!==without.status||
      report.original?.interpretation!==report.without?.interpretation,
    notice:'仮定を除いた結果は未承認です。元モデルの証明・承認には適用しません。'}
}

// A solver core is one conflicting subset, not a minimal explanation.
export function assumptionReviewRows(assumptions=[],audit=null,evidence={}){
  const core=new Set(audit?.core||[])
  const sensitivity=new Map((audit?.sensitivity||[]).map(s=>[s.id,s.without]))
  return assumptions.map(a=>({id:a.id,origin:a.origin||'UNKNOWN',expression:a.expression,
    inCore:core.has(a.id),without:sensitivity.get(a.id)||null,
    evidence:(a.evidenceRefs||[]).map(ref=>({ref,source:evidence[ref]??null}))}))
}

// Only the solver's recorded depth identifies the target frame.
export function renderBmcWitness(doc,host,result){
  if(!Array.isArray(result.witness)||!result.witness.length)return false
  const frames=result.witness,last=frames.length-1
  const target=Number.isInteger(result.depth)&&result.depth>=0&&result.depth<=last?result.depth:null
  const completionByTime=new Map()
  for(const item of Array.isArray(result.modelCompletion)?result.modelCompletion:[]){
    if(!item||!Number.isInteger(item.time)||item.time<0||item.time>last||typeof item.symbol!=='string')continue
    if(!completionByTime.has(item.time))completionByTime.set(item.time,[])
    completionByTime.get(item.time).push(item.symbol)
  }
  let index=target??0
  const make=(tag,text)=>{const el=doc.createElement(tag);el.textContent=text;return el}
  const prev=make('button','前の時点'),next=make('button','次の時点'),jump=make('button','検出時点へ')
  const range=make('input','');range.type='range';range.min='0';range.max=String(last)
  range.setAttribute('aria-label','形式反例の時点')
  const status=make('p',''),frame=make('pre',''),changes=make('p','');status.setAttribute('role','status')
  const timeline=make('section',''),tableHost=make('div',''),filter=make('input',''),changedOnly=make('input','')
  filter.type='search';filter.placeholder='信号名で絞り込み';filter.setAttribute('aria-label','反例の信号名')
  changedOnly.type='checkbox'
  const changedLabel=make('label','変化した信号のみ ');changedLabel.append(changedOnly)
  const rowPrev=make('button','前の信号'),rowNext=make('button','次の信号'),rowStatus=make('span','')
  rowPrev.type=rowNext.type='button'
  const symbolSet=new Set(),changedSymbols=new Set()
  for(let i=0;i<frames.length;i++){
    const a=frames[i-1]||{},b=frames[i]||{}
    for(const symbol of Object.keys(b)){
      symbolSet.add(symbol)
      if(i>0&&Object.hasOwn(a,symbol)&&a[symbol]!=null&&b[symbol]!=null&&
        JSON.stringify(a[symbol])!==JSON.stringify(b[symbol]))changedSymbols.add(symbol)
    }
  }
  const symbols=[...symbolSet].sort()
  let rowOffset=0
  function drawTimeline(){
    const names=symbols.filter(s=>s.toLowerCase().includes(filter.value.trim().toLowerCase())&&
      (!changedOnly.checked||changedSymbols.has(s)))
    rowOffset=Math.min(rowOffset,Math.max(0,Math.floor((names.length-1)/40)*40))
    const first=Math.floor(index/16)*16,stop=Math.min(frames.length,first+16)
    const table=make('table',''),head=make('thead',''),hr=make('tr',''),body=make('tbody','')
    hr.append(make('th','信号'))
    for(let t=first;t<stop;t++){
      const th=make('th',''),b=make('button','T'+t);b.type='button';b.onclick=()=>show(t)
      b.dataset.time=String(t)
      if(t===target)b.textContent+=' · 検出'
      if(t===index)b.setAttribute('aria-current','true')
      th.append(b);hr.append(th)
    }
    head.append(hr);table.append(head,body)
    for(const symbol of names.slice(rowOffset,rowOffset+40)){
      const tr=make('tr',''),th=make('th',symbol);th.scope='row';tr.append(th)
      for(let t=first;t<stop;t++){
        const values=frames[t]||{},previous=frames[t-1]||{},has=Object.hasOwn(values,symbol)&&values[symbol]!=null
        const completed=(completionByTime.get(t)||[]).includes(symbol)
        const changed=t>0&&has&&Object.hasOwn(previous,symbol)&&previous[symbol]!=null&&
          JSON.stringify(values[symbol])!==JSON.stringify(previous[symbol])
        const value=has?String(values[symbol]):'unknown',td=make('td',value+(completed?' *':''))
        td.dataset.time=String(t)
        if(changed){td.dataset.changed='true';td.style.fontWeight='bold';td.title='前時点から変化'}
        if(t===index)td.style.outline='1px solid currentColor'
        if(completed)td.title='Solver の任意補完'
        tr.append(td)
      }
      body.append(tr)
    }
    tableHost.replaceChildren(table)
    rowStatus.textContent=names.length?(rowOffset+1)+'–'+Math.min(rowOffset+40,names.length)+' / '+names.length:'該当信号なし'
    rowPrev.disabled=rowOffset===0;rowNext.disabled=rowOffset+40>=names.length
  }
  tableHost.style.cssText='overflow:auto;max-height:35vh'
  rowPrev.onclick=()=>{rowOffset=Math.max(0,rowOffset-40);drawTimeline()}
  rowNext.onclick=()=>{rowOffset+=40;drawTimeline()}
  filter.oninput=changedOnly.onchange=()=>{rowOffset=0;drawTimeline()}
  timeline.append(make('h4','形式反例の信号表'),filter,changedLabel,rowPrev,rowStatus,rowNext,tableHost,
    make('small','* は Solver の任意補完。未記録値は unknown。'))
  const raw=make('details','');raw.append(make('summary','選択時点の生データ'),frame)
  function show(i){const old=index;index=Math.max(0,Math.min(last,i));range.value=String(index)
    const completed=completionByTime.get(index)||[]
    status.textContent='T'+index+' / T'+last+(index===target?' · Solver 検出時点':'')+
      (completed.length?' · 任意補完: '+completed.join(', '):'')
    frame.textContent=JSON.stringify(frames[index],null,2)
    if(index===0)changes.textContent='初期時点 · 前時点との比較なし'
    else{
      const before=frames[index-1]||{},after=frames[index]||{}
      const keys=new Set([...Object.keys(before),...Object.keys(after)])
      const changed=[...keys].filter(key=>JSON.stringify(before[key])!==JSON.stringify(after[key]))
      changes.textContent='前時点からの変化: '+(changed.length?changed.join(', '):'なし')
    }
    prev.disabled=index===0;next.disabled=index===last
    if(!tableHost.firstChild||Math.floor(old/16)!==Math.floor(index/16))drawTimeline()
    else{
      for(const cell of tableHost.querySelectorAll('[data-time="'+old+'"]')){
        cell.style.outline='';cell.removeAttribute('aria-current')
      }
      for(const cell of tableHost.querySelectorAll('[data-time="'+index+'"]')){
        if(cell.tagName==='TD')cell.style.outline='1px solid currentColor'
        else cell.setAttribute('aria-current','true')
      }
    }
  }
  prev.onclick=()=>show(index-1);next.onclick=()=>show(index+1);jump.onclick=()=>show(target??0)
  jump.disabled=target===null;range.oninput=()=>show(Number(range.value))
  host.append(prev,range,next,jump,status,timeline,changes,raw);show(index);return true
}

export function witnessReplayLabel(result){
  return ({CONFIRMED:'独立再評価で確認済み',MISMATCH:'独立再評価で不一致 · 結論は無効',
    UNKNOWN:'独立再評価は未判定 · 結論は未判定'})[result?.replay]||'独立再評価は未取得'
}

// Each bounded depth has its own solver input, including shorter dead-end paths.
export function renderSolverInputs(doc,host,result){
  const queries=Array.isArray(result?.smtQueries)?result.smtQueries.filter(q=>q&&typeof q.smtlib==='string'):[]
  if(result?.frontierCheck&&typeof result.frontierCheck.smtlib==='string'){
    queries.push({...result.frontierCheck,frontier:true})
  }
  if(!queries.length){host.textContent=result?.smtlib||'Solver 入力は未取得です。';return}
  const make=(tag,text)=>{const el=doc.createElement(tag);el.textContent=text;return el}
  const selector=make('select',''),status=make('p',''),input=make('pre','')
  selector.setAttribute('aria-label','Solver 入力の深さ')
  status.setAttribute('role','status')
  queries.forEach((q,i)=>{
    const option=make('option','T'+q.depth+' · '+(q.frontier?'到達範囲':'対象条件')+' · '+q.result)
    option.value=String(i);selector.append(option)
  })
  const show=i=>{
    const q=queries[i];if(!q)return
    status.textContent='T'+q.depth+' · '+(q.frontier?'到達範囲':'対象条件')+' · '+q.result+(q.digest?' · '+q.digest:'')
    input.textContent=q.smtlib
  }
  const initial=queries.findIndex(q=>q.depth===result.depth)
  selector.value=String(initial<0?queries.length-1:initial)
  selector.onchange=()=>show(Number(selector.value))
  host.replaceChildren(selector,status,input);show(Number(selector.value))
}

export function formalLane(result){
  const cx=result&&result.counterexample
  if(!cx)return {origin:'formal',available:false,steps:[],unknown:['counterexample']}
  return {origin:'formal',available:true,label:'formal counterexample (not simulation)',
    steps:cx.steps.map(s=>({step:s.step,domain:s.domain==null?'unknown':s.domain,
      signals:s.signals.map(g=>({symbol:g.symbol,value:g.value==null?'unknown':String(g.value)}))})),
    initialState:cx.initialState==null?'unknown':cx.initialState,
    assumptionRefs:cx.assumptionRefs||[],violatedProperty:cx.violatedProperty==null?'unknown':cx.violatedProperty,
    unknown:cx.unknown||[],integrityIssues:cx.integrityIssues||[],rejectedSteps:cx.rejectedSteps||0}
}
export function simLane(samples){
  return {origin:'simulation',available:Array.isArray(samples)&&samples.length>0,samples:Array.isArray(samples)?samples:[]}
}
export function acceptFormalResponse(result,snapshot,profile){
  if(!result||typeof result!=='object'||result.state!=='ready'||!['ok','unknown','rejected'].includes(result.status))return {ok:false,reason:'invalid'}
  if(result.snapshotId!==snapshot)return {ok:false,reason:'version-mismatch'}
  if(profile!==undefined&&result.profileId!==profile)return {ok:false,reason:'profile-mismatch'}
  return {ok:true}
}
const add=(doc,parent,tag,text,data={})=>{
  const el=doc.createElement(tag);el.textContent=text;Object.assign(el.dataset,data);parent.append(el);return el
}
export function renderFormal(doc,report){
  const root=doc.createElement('section');root.className='formal-verification'
  for(const r of report.rejected||[])add(doc,root,'p',`未判定: 取り込み拒否 (${r.reason}${r.taskRef?' '+r.taskRef:''})`,{fvRejected:r.reason})
  for(const result of report.results||[]){
    const model=compareModel(result,result.sourceText??null,[])
    const box=add(doc,root,'div','',{fvResult:String(result.taskRef),status:result.normalizedStatus,acceptance:result.acceptance})
    const left=add(doc,box,'div','',{fvSide:'left'})
    add(doc,left,'p',`原文: ${model.left.sourceText}`,{fvSource:''})
    add(doc,left,'p',`仮定: ${model.left.assumptions.join(', ')||'unknown'}`,{fvAssumptions:''})
    if(result.initialStateRef)add(doc,left,'p',`初期条件: ${result.initialStateRef}`)
    for(const [label,ref] of [['仕様原文',result.anchorRef],['コード',result.codeRef]]){
      if(!ref)continue
      const link=add(doc,left,'button',`${label}: ${ref}`,{fvAnchor:ref})
      link.onclick=()=>{
        link.closest('dialog')?.close()
        window.dispatchEvent(new CustomEvent('sael:anchor-jump',{detail:{id:ref}}))
      }
    }
    const right=add(doc,box,'div','',{fvSide:'right'})
    add(doc,right,'p',`property: ${model.right.propertyRef} / ${model.right.status} / ${model.right.acceptance}`,{fvProperty:''})
    const oos=add(doc,right,'ul','',{fvOutOfScope:''})
    for(const o of model.right.outOfScope)add(doc,oos,'li',`${o.kind}: ${o.ref}`,{kind:o.kind})
    const formal=model.lanes.formal,lane=add(doc,box,'div','',{fvLane:'formal',available:String(formal.available)})
    add(doc,lane,'strong',formal.label||'formal counterexample: unknown')
    if(formal.integrityIssues?.length||formal.rejectedSteps)add(doc,lane,'p',
      `反例データ要確認: ${formal.integrityIssues.join(', ')} / 除外step ${formal.rejectedSteps}`,{fvIntegrity:''})
    for(const s of formal.steps)add(doc,lane,'div',`step ${s.step} [${s.domain}] `+s.signals.map(g=>`${g.symbol}=${g.value}`).join(', '),{step:String(s.step)})
    if(formal.available)add(doc,lane,'p',`initial: ${formal.initialState} / violated: ${formal.violatedProperty}`,{fvInitial:''})
    add(doc,box,'div',model.lanes.simulation.available?'simulation waveform':'simulation waveform: なし',{fvLane:'simulation',available:String(model.lanes.simulation.available)})
  }
  return root
}
export function setupFormalVerification(button,{request,snapshot,currentSnapshot=()=>snapshot.snapshotId}){
  const dialog=document.createElement('dialog')
  dialog.id='formal-verification-view';dialog.className='decision-preview';dialog.setAttribute('aria-label','Formal Verification')
  dialog.innerHTML='<header><strong>Formal Verification</strong><button data-fv-reload>再読込</button><button data-close>閉じる</button></header>'+
    '<button data-local-formal>ローカル形式検査 Workbench</button>'+
    '<p role="status" data-fv-status></p><div data-fv-body></div>'
  document.body.append(dialog)
  const status=dialog.querySelector('[data-fv-status]'),body=dialog.querySelector('[data-fv-body]')
  let active=null
  const load=async()=>{
    active?.abort()
    const controller=active=new AbortController(),asked=currentSnapshot()
    status.textContent='取得中…';dialog.dataset.fvStale='true'
    body.replaceChildren()
    try{
      const response=await request(`/api/formal-verification/${asked}`,{signal:controller.signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      if(!response.ok)throw new Error(response.status===409?'スナップショットを再読込してください':'取得できません')
      const data=await response.json()
      if(controller.signal.aborted||asked!==currentSnapshot())return
      if(!acceptFormalResponse(data,asked,snapshot.profileId).ok)throw new Error('版が一致しない応答を破棄しました')
      dialog.dataset.fvVersion=data.snapshotId;dialog.dataset.fvStale='false'
      body.replaceChildren()
      if(data.status!=='ok'||!data.report){status.textContent=`未判定: ${data.reason||''}`;return}
      status.textContent=`取得済み (profile ${data.profileId})`
      body.append(renderFormal(document,data.report))
    }catch(error){
      if(!controller.signal.aborted&&controller===active&&error.name!=='AbortError'){
        status.textContent=error.message;body.replaceChildren()
      }
    }
  }
  dialog.querySelector('[data-close]').onclick=()=>dialog.close()
  dialog.addEventListener('close',()=>{active?.abort();active=null})
  dialog.querySelector('[data-fv-reload]').onclick=load
  const local=setupLocalFormal({request,snapshot})
  dialog.querySelector('[data-local-formal]').onclick=local.open
  button.onclick=()=>{
    const raw=button.dataset.coverageFormal
    delete button.dataset.coverageFormal
    if(raw){local.open(JSON.parse(raw));return}
    dialog.showModal();load()
  }
}
// Left: requirement text and assumptions. Right: property, result and what is not covered.
export function compareModel(result,sourceText,simSamples){
  return {
    left:{sourceText:sourceText==null?'unknown':sourceText,assumptions:result.assumptionRefs?.length?result.assumptionRefs:(result.counterexample&&result.counterexample.assumptionRefs)||[]},
    right:{propertyRef:result.propertyRef==null?'unknown':result.propertyRef,status:result.normalizedStatus,
      acceptance:result.acceptance,outOfScope:result.outOfScope||[]},
    lanes:{formal:formalLane(result),simulation:simLane(simSamples)}}
}

// Source-bound local models use a separate workflow from imported formal reports.
export function setupLocalFormal({request,snapshot}){
  const dialog=document.createElement('dialog');dialog.className='decision-preview local-formal-workbench'
  dialog.setAttribute('aria-label','ローカル形式検査 Workbench')
  dialog.style.cssText='width:min(1200px,94vw);max-width:94vw;max-height:90vh;overflow:auto'
  dialog.innerHTML='<header><strong>ローカル形式検査 Workbench</strong><button data-close>閉じる</button></header>'+
    '<p>登録原文に固定したモデルを独立承認して検査します。Solver の結果は元 RTL 全体の証明を示しません。</p>'+
    '<label>原文範囲 <select data-scope></select></label> <button data-refresh>モデル更新</button>'+
    '<p data-version></p><p data-progress role="status"></p><label>担当者（自己申告） <input data-actor maxlength="128"></label> '+
    '<label>操作理由 <input data-reason maxlength="2000"></label><p data-status role="status"></p>'+
    '<details><summary>モデルを登録</summary><p>types、evidence、assumptions、obligations、approximation を明示してください。</p>'+
    '<textarea data-spec rows="8" style="width:100%" placeholder="形式モデル JSON"></textarea>'+
    '<button data-evidence>原文根拠を確認</button> <button data-preview>モデルを確認</button> <button data-save disabled>保存</button></details>'+
    '<div data-local-compare style="display:grid;grid-template-columns:minmax(160px,1fr) minmax(180px,1fr) minmax(260px,2fr);gap:.7rem">'+
    '<section><h4>モデル</h4><div data-models></div><button data-model-next disabled>次のモデル</button></section>'+
    '<section><h4>検査義務</h4><div data-obligations></div><button data-prev disabled>前へ</button> <button data-next disabled>次へ</button></section>'+
    '<section><h4>原文・形式式</h4><pre data-source style="white-space:pre-wrap;max-height:35vh;overflow:auto"></pre>'+
    '<h4>変換監査</h4><button data-translation disabled>変換対応を表示</button> '+
    '<button data-translation-next disabled>次の対応</button><pre data-mapping style="white-space:pre-wrap;max-height:20vh;overflow:auto"></pre>'+
    '<h4>仮定監査</h4><button data-assumption-check disabled>仮定整合性を検査</button>'+
    '<p data-assumption-status role="status"></p>'+
    '<details><summary>監査結果の詳細</summary><pre data-assumption-raw style="white-space:pre-wrap;max-height:15vh;overflow:auto"></pre></details>'+
    '<div data-assumptions style="max-height:25vh;overflow:auto"></div>'+
    '<label>除外する仮定 <select data-without disabled></select></label> <button data-what-preview disabled>比較を確認</button> '+
    '<section data-what-confirm hidden><pre data-what-plan style="white-space:pre-wrap;max-height:20vh;overflow:auto"></pre>'+
    '<button data-what-run>仮定を除いて検査</button> <button data-what-cancel>取消</button></section><pre data-what-result style="white-space:pre-wrap;max-height:25vh;overflow:auto"></pre>'+
    '<h4>Solver 結果・範囲</h4><p data-result-summary role="status"></p><pre data-result style="white-space:pre-wrap;max-height:35vh;overflow:auto"></pre>'+
    '<details><summary>Solver 入力（SMT-LIB）</summary><div data-smtlib style="white-space:pre-wrap;max-height:25vh;overflow:auto"></div></details>'+
    '<div data-witness></div><button data-review>モデルの独立承認を確認</button> <button data-approve disabled>承認</button> '+
    '<section><h4>選択した結果の独立レビュー</h4><p data-result-review-status role="status"></p>'+
    '<label>判断 <select data-result-decision><option value="HOLD">保留</option><option value="APPROVE">結果を承認</option><option value="REJECT">却下</option></select></label> '+
    '<button data-result-preview disabled>判断を確認</button><section data-result-confirm hidden>'+
    '<pre data-result-plan></pre><button data-result-commit>判断を記録</button> <button data-result-cancel>取消</button></section></section>'+
    '<button data-export disabled>選択義務の証跡 JSON を保存</button> '+
    '<button data-run disabled>次の義務を実行確認</button> <button data-diagnose disabled>仮定感度</button> '+
    '<section data-run-confirm hidden><h4>実行範囲の確認</h4><pre data-run-plan style="white-space:pre-wrap;max-height:25vh;overflow:auto"></pre>'+
    '<button data-run-execute>この義務を実行</button> <button data-run-cancel>取り消し</button></section>'+
    '<button data-running-cancel hidden>実行中の検査を取消</button>'+
    '<button data-execution-history>実行履歴を表示</button> <button data-execution-next disabled>次の履歴</button>'+
    '<pre data-execution-log style="white-space:pre-wrap;max-height:25vh;overflow:auto"></pre>'+
    '<button data-retry disabled>未決着を再実行確認</button> '+
    '<button data-attempts disabled>過去の試行を表示</button> <button data-attempts-next disabled>次の試行</button>'+
    '<pre data-attempt-history style="white-space:pre-wrap;max-height:25vh;overflow:auto"></pre>'+
    '<section data-check-confirm hidden><h4>形式検査の操作範囲</h4><pre data-check-plan style="white-space:pre-wrap;max-height:25vh;overflow:auto"></pre>'+
    '<button data-check-execute>実行する</button> <button data-check-cancel>取り消し</button></section></section></div>'
  document.body.append(dialog)
  const $=k=>dialog.querySelector('[data-'+k+']')
  const panes=$('local-compare')
  mountComparisonLayout(document,panes,[...panes.children])
  const node=(tag,text)=>{const n=document.createElement(tag);n.textContent=text;return n}
  const pretty=v=>JSON.stringify(v,null,2)
  let generation=0,editVersion=0,controller=null,model=null,offset=0,modelNext=null,selected=null,preview=null,approval=null
  let busy=false,translationNext=null,runPreview=null,whatPreview=null,checkPreview=null,attemptNext=null,inspectedDetail=null,resultReviewPreview=null
  function clearResultReview(){resultReviewPreview=null;$('result-confirm').hidden=true;$('result-plan').textContent=''}
  $('result-decision').onchange=clearResultReview
  $('result-cancel').onclick=clearResultReview
  function clearCheck(){checkPreview=null;$('check-confirm').hidden=true;$('check-plan').textContent=''}
  function clearRunPreview(){runPreview=null;$('run-confirm').hidden=true;$('run-plan').textContent=''}
  function clearWhat(){whatPreview=null;$('what-confirm').hidden=true;$('what-plan').textContent=''}
  function invalidate(){editVersion++;preview=approval=null;clearRunPreview();clearWhat();clearCheck();$('save').disabled=$('approve').disabled=true}
  function identity(){
    const actor=$('actor').value.trim(),reason=$('reason').value.trim()
    if(!actor||!reason)throw Error('担当者と操作理由を入力してください。')
    return {actor,reason}
  }
  async function api(operation,payload={},write=false){
    const signal=controller?.signal
    const who=write?identity():{actor:'',reason:''}
    const response=await request('/api/v1/formal-workbench',{method:'POST',signal,
      headers:{'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
      body:JSON.stringify({snapshot:snapshot.snapshotId,operation,payload,...who})})
    const data=await response.json()
    if(!response.ok)throw Error(data.message||'形式検査を取得できません。')
    if(data.snapshotId!==snapshot.snapshotId)throw Error('snapshot が変更されました。')
    return data.data
  }
  const scoped=(operation,payload={},write=false)=>api(operation,{scopeId:$('scope').value,...payload},write)
  function action(key,fn){$(key).onclick=async()=>{
    if(busy)return
    busy=true;const id=generation
    try{await fn();if(id===generation&&$('status').textContent==='処理中…')$('status').textContent='取得しました。'}
    catch(e){if(id===generation&&e.name!=='AbortError')$('status').textContent=e.message}
    // An aborted older request must not unlock a newer scope's operation.
    finally{if(id===generation)busy=false}
  }}
  function clearDetail(){
    clearResultReview();$('result-preview').disabled=true;$('result-review-status').textContent=''
    inspectedDetail=null;$('assumption-raw').textContent=''
    clearCheck();attemptNext=null;$('attempts').disabled=$('attempts-next').disabled=true;$('attempt-history').textContent=''
    selected=null;for(const k of ['source','assumptions','result','witness','smtlib'])$(k).replaceChildren()
    $('diagnose').disabled=$('retry').disabled=true
    $('export').disabled=true
    $('assumption-status').textContent=''
    $('result-summary').textContent=''
    $('mapping').textContent='';$('translation-next').disabled=true;translationNext=null
    clearWhat();$('without').replaceChildren();$('without').disabled=$('what-preview').disabled=true;$('what-result').textContent=''
  }
  function renderAssumptions(detail,audit){
    const host=$('assumptions');host.replaceChildren()
    $('assumption-status').textContent=audit?
      '仮定集合 '+(audit.assumptionStatus||'unknown')+' · Solver '+audit.result+
        (audit.assumptionStatus==='inconsistent'?' · 矛盾集合は最小とは限りません。':''):'仮定整合性は未検査'
    $('assumption-raw').textContent=audit?pretty(audit):''
    for(const row of assumptionReviewRows(detail.assumptions,audit,detail.evidence)){
      const item=node('div','');item.append(node('strong',row.id+' · '+row.origin))
      item.append(node('pre',pretty(row.expression)))
      if(row.inCore)item.append(node('p','矛盾集合に含まれます（最小性未確認）'))
      if(row.without)item.append(node('p','この仮定を除いた検査 '+row.without))
      for(const e of row.evidence){
        const details=document.createElement('details'),label=node('summary','根拠 '+e.ref)
        details.append(label,node('pre',e.source?pretty(e.source):'根拠未解決'));item.append(details)
      }
      if(!row.evidence.length)item.append(node('small','根拠参照なし'))
      host.append(item)
    }
    if(!detail.assumptions.length)host.append(node('p','登録された仮定なし'))
  }
  async function inspect(index){
    clearResultReview();$('result-preview').disabled=true;$('result-review-status').textContent=''
    if(!model)return
    clearCheck();attemptNext=null;$('attempts').disabled=$('attempts-next').disabled=true;$('attempt-history').textContent=''
    clearWhat();$('what-result').textContent='';$('without').replaceChildren();$('without').disabled=$('what-preview').disabled=true
    const d=await scoped('inspect',{modelDigest:model.modelDigest,index});selected=index
    const refs=new Set(d.obligation.evidenceRefs||[])
    $('source').textContent=pretty({obligation:d.obligation,types:d.types,evidence:Object.fromEntries([...refs].map(k=>[k,d.evidence[k]]))})
    inspectedDetail=d;renderAssumptions(d,d.assumptionAudit)
    const r=d.result||{}
    $('result-preview').disabled=!d.result||!model.approval||d.model.engineStale
    $('result-review-status').textContent=d.resultReview
      ?d.resultReview.decision+' · '+d.resultReview.actor+' · 版 '+d.resultReview.revision
      :'未レビュー · RTL 全体の証明にはなりません。'
    $('export').disabled=!d.result
    const summary=formalResultSummary(r,d.obligation)
    $('result-summary').textContent=summary.status+' · '+summary.meaning+' · '+summary.scope+
      ' · Solver '+(r.solver||'未取得')+' · '+summary.applicability+' · 元 RTL 全体の証明ではありません。'
    const {smtlib,smtQueries,frontierCheck,...result}=r
    renderSolverInputs(document,$('smtlib'),r)
    $('result').textContent=pretty({result,diagnostics:d.diagnostics,approximation:d.approximation,timeoutMs:d.timeoutMs,resourceLimit:result?.resourceLimit??d.resourceLimit??null,
      scope:d.obligation.mode||'STATIC',bound:d.obligation.bound??null})
    const lane=$('witness');lane.replaceChildren(node('strong','形式反例 / Solver witness'))
    if(r.witness)lane.append(node('p',witnessReplayLabel(r)))
    if(Array.isArray(r.witness))renderBmcWitness(document,lane,r)
    else if(r.witness){
      const completed=new Set((r.modelCompletion||[]).filter(x=>typeof x==='string'))
      for(const [symbol,value] of Object.entries(r.witness)){
        lane.append(node('p',symbol+' · '+JSON.stringify(d.types[symbol]??null)+' = '+JSON.stringify(value)+
          (completed.has(symbol)?' · 任意補完':'')))
      }
    }
    else lane.append(node('p','反例なし、または未取得'))
    lane.append(node('small','シミュレーション波形は別の実行証跡です。'))
    $('diagnose').disabled=!model.approval||!d.result||d.obligation.mode==='BMC'||d.obligation.kind==='REPLAY'
    $('retry').disabled=!model.approval||!d.result||(['SAT','UNSAT'].includes(r.result)&&
      !(r.result==='SAT'&&r.replay==='UNKNOWN'))
    $('attempts').disabled=!d.result
    if(model.approval&&d.result&&d.obligation.mode!=='BMC'&&d.obligation.kind!=='REPLAY'){
      for(const a of d.assumptions)$('without').add(new Option(a.id+' · '+a.origin,a.id))
      $('without').disabled=$('what-preview').disabled=!d.assumptions.length
    }
  }
  async function obligations(start=0){
    if(!model)return
    clearRunPreview()
    const d=await scoped('obligations',{modelDigest:model.modelDigest,offset:start})
    model=d.model;offset=start;clearDetail();const host=$('obligations');host.replaceChildren()
    for(const o of d.items){
      const b=node('button',o.id+' · '+o.kind+' · '+o.result);b.style.display='block'
      b.onclick=async()=>{if(busy)return;busy=true;try{await inspect(o.index)}catch(e){$('status').textContent=e.message}finally{busy=false}}
      host.append(b)
    }
    $('prev').disabled=start===0;$('next').disabled=d.next===null
    $('run').disabled=!model.approval||model.completed>=model.total
    $('review').disabled=!!model.approval
    $('translation').disabled=false
    $('assumption-check').disabled=false
    $('version').textContent='Snapshot '+snapshot.snapshotId+' · Profile '+snapshot.profileId+' · 原文範囲 '+$('scope').value+
      ' · Model '+model.modelDigest+' · '+model.approximation+' · 実行 '+model.completed+'/'+model.total+
      ' · '+(model.approval?'承認 '+model.approval.reviewer:'未承認')
    const p=model.progress
    $('progress').textContent=p?'SAT/UNSAT 判定済み '+p.decided+'/'+model.total+' · 未判定 '+p.remaining+
      ' · 結果内訳 '+JSON.stringify(p.statuses)+' · 結果承認率は未評価。判定済み件数は証明成功数を示しません。':''
    const c=model.coverage
    if(c){
      const rate=value=>value==null?'割合なし':(value*100).toFixed(1)+'%'
      $('progress').textContent='登録モデル内の期待義務 '+c.expected+' · 結果記録 '+c.recorded+
        ' ('+rate(c.recordedRate)+') · 未記録 '+c.notRecorded+' · SAT/UNSAT '+c.decided+
        ' ('+rate(c.decidedRate)+') · 未判定 '+c.undecided+' · 結果内訳 '+JSON.stringify(c.statuses)+
        ' · BMC 判定 '+c.boundedDecided+' · モデル承認 '+(c.modelApproved?'済み':'未承認')+
        ' · 結果レビュー '+c.resultReviews.reviewed+' · 結果承認 '+c.resultReviews.approved+
        ' ('+rate(c.approvedRate)+') · 承認済み除外・プロジェクト分母・証明成功率は未評価。'+
        (model.engineStale?' · エンジン版が異なるため再確認が必要。':'')+
        (c.unexpectedOrdinals.length?' · 対象外の記録 '+c.unexpectedOrdinals.length+' 件を集計から除外。':'')
    }
  }
  async function models(start=0){
    if(!$('scope').value)return
    const d=await scoped('models',{offset:start});modelNext=d.next
    $('model-next').disabled=d.next===null;const host=$('models');host.replaceChildren()
    for(const m of d.items){
      const b=node('button',m.modelDigest.slice(0,12)+' · '+(m.approval?'承認済み':'未承認'));b.style.display='block'
      b.onclick=async()=>{if(busy)return;busy=true;try{model=m;invalidate();await obligations()}catch(e){$('status').textContent=e.message}finally{busy=false}}
      host.append(b)
    }
    if(!d.items.length)host.append(node('p','登録モデルなし'))
  }
  async function resetScope(){
    model=null;invalidate();clearDetail();$('models').replaceChildren();$('obligations').replaceChildren()
    $('version').textContent=$('progress').textContent='';$('review').disabled=$('run').disabled=$('prev').disabled=$('next').disabled=true
    $('translation').disabled=true
    $('assumption-check').disabled=true;$('assumption-status').textContent=''
    await models()
  }
  action('refresh',async()=>{invalidate();await resetScope()})
  action('model-next',async()=>{if(modelNext!==null)await models(modelNext)})
  action('prev',()=>obligations(Math.max(0,offset-50)))
  action('next',()=>obligations(offset+50))
  async function translation(start=0){
    if(!model)return
    const d=await scoped('translation',{modelDigest:model.modelDigest,offset:start})
    translationNext=d.next;$('translation-next').disabled=d.next===null
    $('mapping').textContent=pretty({audit:d.audit,mappings:d.items})
  }
  action('translation',()=>translation())
  action('translation-next',()=>translation(translationNext))
  async function checkPlan(operation,index=null){
    if(!model)return
    clearCheck();const dg=model.modelDigest,version=editVersion
    const plan=await scoped(operation==='audit'?'assumption-audit-preview':'retry-preview',
      {modelDigest:dg,...(index!==null?{index}:{})})
    if(version!==editVersion||dg!==model?.modelDigest||(index!==null&&index!==selected))return
    checkPreview={operation,dg,index,token:plan.previewDigest}
    $('check-plan').textContent=pretty(plan);$('check-confirm').hidden=false;$('check-execute').focus()
  }
  action('assumption-check',()=>checkPlan('audit',selected))
  action('evidence',async()=>{const spec=JSON.parse($('spec').value)
    const r=await scoped('formal-evidence-preview',{evidence:spec.evidence},true);$('source').textContent=pretty(r.evidence)})
  action('preview',async()=>{invalidate();const version=editVersion,spec=JSON.parse($('spec').value)
    const r=await scoped('formal-preview',spec,true);if(version!==editVersion)return
    preview={spec,token:r.previewDigest};$('save').disabled=false
    $('status').textContent='モデル確認 '+r.modelDigest+' · 義務 '+r.obligations})
  action('save',async()=>{if(!preview)throw Error('先にモデルを確認してください。')
    const r=await scoped('formal-save',{spec:preview.spec,previewDigest:preview.token},true)
    invalidate();await models();$('status').textContent='保存 '+r.modelDigest})
  action('review',async()=>{if(!model)return;const version=editVersion
    const r=await scoped('formal-approve-preview',{modelDigest:model.modelDigest},true);if(version!==editVersion)return
    approval={token:r.previewDigest,digest:model.modelDigest};$('approve').disabled=false;$('status').textContent='独立承認確認 '+pretty(r)})
  action('approve',async()=>{if(!approval||approval.digest!==model?.modelDigest)throw Error('承認対象を確認してください。')
    await scoped('formal-approve',{modelDigest:model.modelDigest,previewDigest:approval.token},true)
    invalidate();await obligations();await models();$('status').textContent='承認を記録しました。'})
  action('result-preview',async()=>{
    clearResultReview()
    if(!model||selected===null||!inspectedDetail?.result)return
    const dg=model.modelDigest,index=selected,decision=$('result-decision').value
    const plan=await scoped('formal-result-review-preview',{modelDigest:dg,index,decision},true)
    if(dg!==model?.modelDigest||index!==selected||decision!==$('result-decision').value)return
    resultReviewPreview={dg,index,decision,token:plan.previewDigest}
    $('result-plan').textContent=pretty(plan);$('result-confirm').hidden=false
  })
  action('result-commit',async()=>{
    const p=resultReviewPreview
    if(!p||p.dg!==model?.modelDigest||p.index!==selected||p.decision!==$('result-decision').value)
      throw Error('判断対象を再確認してください。')
    await scoped('formal-result-review',{modelDigest:p.dg,index:p.index,decision:p.decision,previewDigest:p.token},true)
    clearResultReview();await inspect(p.index);$('status').textContent='結果レビューを記録しました。'
  })
  action('run',async()=>{if(!model)return;clearRunPreview();const dg=model.modelDigest,version=editVersion
    const plan=await scoped('run-preview',{modelDigest:dg})
    if(dg!==model?.modelDigest||version!==editVersion)return
    runPreview={digest:dg,token:plan.previewDigest};$('run-plan').textContent=pretty(plan)
    $('run-confirm').hidden=false;$('run-execute').focus()})
  action('run-cancel',async()=>{clearRunPreview();$('run').focus()})
  action('run-execute',async()=>{if(!runPreview||runPreview.digest!==model?.modelDigest)throw Error('実行範囲を再確認してください。')
    const p=runPreview;clearRunPreview()
    const scopeId=$('scope').value
    $('running-cancel').hidden=false
    $('running-cancel').onclick=async()=>{
      try{
        const r=await api('formal-cancel',{scopeId,modelDigest:p.digest},true)
        $('status').textContent=r.cancelRequested?'取消を要求しました。':'実行は既に終了しています。'
      }catch(e){$('status').textContent=e.message}
    }
    try{
      const r=await api('formal-run',{scopeId,modelDigest:p.digest,previewDigest:p.token},true)
      if(r.result==='CANCELED'){$('status').textContent='検査を取消しました。結果は保存されていません。';return}
      await obligations(offset);$('status').textContent='次の義務の実行を記録しました。'
    }finally{$('running-cancel').hidden=true;$('running-cancel').onclick=null}
  })
  let executionOffset=null
  async function executionHistory(offset){
    if(!model)return
    const dg=model.modelDigest, r=await scoped('execution-history',{modelDigest:dg,offset})
    if(dg!==model?.modelDigest)return
    $('execution-log').textContent=pretty(r.items)
    executionOffset=r.next;$('execution-next').disabled=r.next===null
  }
  action('execution-history',async()=>executionHistory(0))
  action('execution-next',async()=>{if(executionOffset!==null)await executionHistory(executionOffset)})
  action('diagnose',async()=>{if(!model||selected===null)return
    await scoped('formal-diagnose',{modelDigest:model.modelDigest,index:selected},true);await inspect(selected)})
  action('export',async()=>{if(!model||selected===null)return
    const i=selected,d=await scoped('evidence-bundle',{modelDigest:model.modelDigest,index:i})
    const url=URL.createObjectURL(new Blob([pretty(d)],{type:'application/json'}))
    const a=document.createElement('a');a.href=url;a.download='formal-evidence-'+model.modelDigest.slice(0,12)+'-'+i+'.json'
    document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000)})
  $('without').onchange=clearWhat
  action('what-preview',async()=>{if(!model||selected===null||!$('without').value)return
    clearWhat();const dg=model.modelDigest,i=selected,aid=$('without').value,version=editVersion
    const p=await scoped('sensitivity-preview',{modelDigest:dg,index:i,assumptionId:aid})
    if(version!==editVersion||dg!==model?.modelDigest||i!==selected||aid!==$('without').value)return
    whatPreview={dg,i,aid,token:p.previewDigest};$('what-plan').textContent=pretty(p);$('what-confirm').hidden=false})
  action('what-cancel',async()=>clearWhat())
  action('what-run',async()=>{const p=whatPreview
    if(!p||p.dg!==model?.modelDigest||p.i!==selected||p.aid!==$('without').value)throw Error('比較を再確認してください。')
    const version=editVersion,obligation=inspectedDetail?.obligation
    clearWhat();const r=await scoped('formal-sensitivity',{modelDigest:p.dg,index:p.i,assumptionId:p.aid,previewDigest:p.token},true)
    if(version!==editVersion||p.dg!==model?.modelDigest||p.i!==selected||p.aid!==$('without').value)return
    const c=sensitivityComparison(r,obligation)
    $('what-result').textContent='除外仮定 '+c.assumption+' · '+c.scope+'\n元: '+c.original.status+' · '+c.original.meaning+
      '\n除外後: '+c.without.status+' · '+c.without.meaning+'\n結果 '+(c.changed?'変化あり':'変化なし')+
      '\n'+c.notice+'\n\n'+pretty(r)})
  action('retry',()=>selected===null?undefined:checkPlan('retry',selected))
  action('check-cancel',async()=>clearCheck())
  action('check-execute',async()=>{
    const p=checkPreview
    if(!p||p.dg!==model?.modelDigest||(p.index!==null&&p.index!==selected))throw Error('操作範囲を再確認してください。')
    clearCheck()
    const payload={modelDigest:p.dg,previewDigest:p.token}
    if(p.operation==='audit'){
      const r=await scoped('formal-assumption-audit',{...payload,...(p.index!==null?{index:p.index}:{})},true)
      if(inspectedDetail)renderAssumptions(inspectedDetail,r)
      else{$('assumption-status').textContent='仮定集合 '+r.assumptionStatus;$('assumption-raw').textContent=pretty(r)}
    }else{
      await scoped('formal-retry',{...payload,index:p.index},true);await obligations(offset);await inspect(p.index)
    }
  })
  async function attempts(start=0){
    if(!model||selected===null)return
    const d=await scoped('attempts',{modelDigest:model.modelDigest,index:selected,offset:start})
    attemptNext=d.next;$('attempts-next').disabled=d.next===null
    $('attempt-history').textContent=d.items.length?pretty(d.items):'過去の試行はありません。'
  }
  action('attempts',()=>attempts())
  action('attempts-next',()=>attempts(attemptNext))
  for(const k of ['actor','reason','spec'])$(k).oninput=invalidate
  $('scope').onchange=()=>{generation++;controller?.abort();controller=new AbortController();busy=false
    resetScope().catch(e=>{$('status').textContent=e.message})}
  $('close').onclick=()=>dialog.close()
  dialog.onclose=()=>{generation++;controller?.abort();busy=false;invalidate()}
  return {async open(target){
    dialog.showModal();generation++;controller?.abort();controller=new AbortController();invalidate()
    $('status').textContent='処理中…';$('scope').replaceChildren()
    try{const r=await api('scopes');for(const s of r.scopes)$('scope').add(new Option(s.scopeId,s.scopeId))
      if(!r.scopes.length){$('status').textContent='この snapshot の原文範囲がありません。原文カバレッジで範囲を登録してください。';return}
      if(target?.scopeId){
        if(![...$('scope').options].some(o=>o.value===target.scopeId))throw Error('選択した原文範囲は利用できません。')
        $('scope').value=target.scopeId
      }
      await resetScope()
      if(target?.modelDigest&&target?.obligationId){
        const location=await scoped('locate',{modelDigest:target.modelDigest,obligationId:target.obligationId})
        model=location.model
        await obligations(Math.floor(location.index/50)*50)
        await inspect(location.index)
        $('status').textContent='網羅性で選択した検査義務を表示しました。'
      }else $('status').textContent='原文範囲を取得しました。'
    }catch(e){if(e.name!=='AbortError')$('status').textContent=e.message}
  }}
}
