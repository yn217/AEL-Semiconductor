import {checkpointAuditLabel,renderEvidenceAudit,assessRetestConditions} from '../verification-plan/result-evidence-audit.mjs'
// FAIL analysis display (docs/62 9.3). Core (failure_analysis.build_view) decides every state; this module only
// draws the three columns and never recomputes confirmation, order or unknown. Missing values show as 'unknown'.
export const UNKNOWN='unknown'
const text=v=>v===undefined||v===null||v===''?UNKNOWN:String(v)
// Typed values ({state,value}) from the Core show their value only when known; unavailable is unknown.
export function valueText(v){
  if(v&&typeof v==='object'&&'state' in v)return v.state==='known'?text(v.value):UNKNOWN
  return text(v)
}

export function buildColumns(data){
  const first=data?.firstObservedMismatch||{state:UNKNOWN}
  return {
    first:{state:first.state||UNKNOWN,eventTime:first.eventTime,refs:first.mismatchRefs||[],
      observations:first.observations||[],timeGroups:first.timeGroups||[],reason:first.reason},
    failures:data?.reportedFailures||[],
    clusters:data?.failureClusters||[],
    candidates:data?.causalCandidates||[],
    prior:data?.priorRunFailures||[],
    ranges:data?.waveRanges||[],
    excluded:data?.excluded||[]
  }
}

// Only explicit failure references associate hypotheses with a failure.
export function candidatesByFailure(candidates){
  const index=new Map()
  for(const candidate of candidates){
    if(typeof candidate.failureRef!=='string'||!candidate.failureRef)continue
    if(!index.has(candidate.failureRef))index.set(candidate.failureRef,[])
    index.get(candidate.failureRef).push(candidate)
  }
  return index
}

// Keep the DOM bounded even when a run reports many failures.
export function pageWindow(items,offset=0,size=100){
  const start=Math.max(0,Math.min(offset,Math.max(0,Math.ceil(items.length/size)-1)*size))
  return {items:items.slice(start,start+size),start,total:items.length,
    previous:start?Math.max(0,start-size):null,next:start+size<items.length?start+size:null}
}

// Missing configuration is never treated as an equal configuration.
export function compareRunConditions(a,b){
  return Object.fromEntries(['inputs','tool','seed','profileId'].map(key=>{
    const x=a?.manifest?.[key],y=b?.manifest?.[key]
    if(x==null||y==null||x===''||y===''||
      (key==='inputs'&&((Array.isArray(x)&&!x.length)||(Array.isArray(y)&&!y.length))))return [key,'unknown']
    const canonical=v=>Array.isArray(v)?v.map(canonical):v&&typeof v==='object'?
      Object.fromEntries(Object.keys(v).sort().map(k=>[k,canonical(v[k])])):v
    return [key,JSON.stringify(canonical(x))===JSON.stringify(canonical(y))?'same':'different']
  }))
}

// A matching manifest and a later PASS do not establish the original cause.
export function compareCheckpointResults(before,after){
  if(!before||!after||before.recordId===after.recordId||!before.runId||!after.runId||before.runId===after.runId)
    return {state:'unknown',reasons:['異なる実行を2件選択してください。']}
  const identity=['patternId','checkpointId']
  if(identity.some(k=>!before[k]||!after[k]))
    return {state:'unknown',reasons:['パタンとチェックポイントの対応を確認できません。']}
  if(identity.some(k=>before[k]!==after[k]))
    return {state:'different_target',reasons:['異なるパタンまたはチェックポイントです。']}
  const conditions=compareRunConditions(before,after)
  const reproduction=assessRetestConditions(before,after)
  const reasons=[]
  for(const [key,state] of Object.entries(conditions)){
    if(state!=='same')reasons.push(key+' · '+(state==='different'?'条件差あり':'条件不明'))
  }
  for(const [label,run] of [['旧',before],['新',after]]){
    if(run.freshness!=='current'||run.provenance==='synthetic'||run.commandCheck!=='matched')
      reasons.push(label+'証跡の現行性・実行条件を要確認')
    if(run.resultAudit?.status==='SUSPECT'||run.resultAudit?.status==='UNVERIFIED')
      reasons.push(label+'判定根拠の確認が必要')
  }
  if(reproduction.differences.length)reasons.push('再現条件の相違: '+reproduction.differences.join(', '))
  if(reproduction.missing.length)reasons.push('再現条件の未記録: '+reproduction.missing.join(', '))
  let state='unresolved'
  if(before.status==='fail'&&after.status==='fail')state='fail_recorded'
  else if(before.status==='fail'&&after.status==='pass')state='pass_recorded'
  else if(before.status!=='fail')reasons.push('旧結果がFAILではありません')
  else reasons.push('新結果で解消を確認できません')
  return {state,conditions,reproduction,reasons,causeConfirmed:false}
}

// Match only explicit checkpoint obligations on the recorded run.
export function regressionHandoffs(data,{snapshotId,profileId,runId,pattern,checkpoint}){
  if(data?.status!=='ok'||data.snapshotId!==snapshotId||data.profileId!==profileId)return []
  const checkpointId=pattern+'/'+checkpoint, matches=[]
  for(const batch of data.batches||[]){
    for(const attempt of batch.attempts||[]){
      if(attempt.runId!==runId||attempt.snapshotId!==snapshotId||attempt.profileId!==profileId||
        !Array.isArray(attempt.requiredCheckpointIds)||!attempt.requiredCheckpointIds.includes(checkpointId))continue
      const target=(batch.requiredTargets||[]).find(t=>t.testRef===attempt.testRef&&t.profileId===profileId&&
        t.seed===attempt.seed&&t.compileDigest===attempt.compileDigest&&t.runOptionsDigest===attempt.runOptionsDigest)
      if(!target)continue
      matches.push({batchId:batch.id,attemptId:attempt.attemptId,runId,checkpointId,
        target:{testRef:target.testRef,profileId,seed:target.seed,compileDigest:target.compileDigest,
          runOptionsDigest:target.runOptionsDigest},snapshotId,execution:'not_requested'})
    }
  }
  return matches
}

export function setupFailureAnalysis(button,{request,snapshot,profileId,waveFiles=[],openWave,openSource,resolveAnchor}){
  const waveIds=new Set(waveFiles.filter(f=>/\.vcd$/i.test(f.path||'')).map(f=>f.id))
  const dialog=document.createElement('dialog')
  dialog.id='failure-analysis-view';dialog.className='decision-preview';dialog.setAttribute('aria-label','FAIL原因解析')
  dialog.innerHTML='<header><strong>FAIL原因解析 (手動登録の閲覧)</strong><button data-close>閉じる</button></header>'+
    '<label>対象profile <input data-fa-target-profile></label> <label>対象版 <input data-fa-target-snapshot></label> <button data-fa-load>読込</button>'+
    '<details><summary>登録済み実行の FAIL を確認</summary><form data-recorded-form>'+
    '<label>パタン ID <input data-pattern required></label> <label>チェックポイント ID <input data-checkpoint required></label> '+
    '<button>FAIL 証跡を取得</button><button type="button" data-recorded-all>全結果を比較</button></form>'+
    '<p data-recorded-status role="status"></p><div data-recorded-groups></div><div data-recorded-list></div>'+
    '<section><h4>旧新 Run の比較</h4><p>先に旧FAIL、次に新Runを選択してください。</p>'+
    '<button data-compare-swap>旧新を入替</button><button data-compare-clear>選択解除</button>'+
    '<div data-run-compare></div></section></details>'+
    '<p role="status" data-fa-status></p>'+
    '<div style="display:flex;gap:1em"><section data-fa-col="first"><h4>最初の観測不一致</h4></section>'+
    '<section data-fa-col="reported"><h4>報告されたFAIL</h4></section>'+
    '<section data-fa-col="candidates"><h4>原因候補</h4></section></div>'+
    '<section data-fa-clusters></section><div data-fa-prior></div><div data-fa-ranges></div><div data-fa-excluded-list></div><p data-fa-selected></p>'+
    '<nav aria-label="FAIL連続確認" data-fa-navigation></nav><div data-fa-comparison></div>' +
    '<section aria-label="選択対象の根拠"><h4>選択対象の詳細</h4><div data-fa-detail></div>'+
    '<div data-fa-wave-links></div></section>'
  document.body.append(dialog)
  const q=s=>dialog.querySelector(s)
  const status=q('[data-fa-status]')
  let activeRequest=null, dependencyRequest=null, sourceRequest=null, generation=0
  const log=[];dialog.dataset.faLog='[]'
  const record=e=>{log.push(e);dialog.dataset.faLog=JSON.stringify(log)}
  const clear=()=>{
    sourceRequest?.abort()
    dependencyRequest?.abort();dependencyRequest=null
    for(const s of ['first','reported','candidates']){
      const col=q(`[data-fa-col="${s}"]`)
      col.replaceChildren(col.querySelector('h4'))
    }
    for(const s of ['[data-fa-prior]','[data-fa-ranges]','[data-fa-excluded-list]','[data-fa-clusters]'])q(s).replaceChildren()
    q('[data-fa-selected]').textContent='';q('[data-fa-detail]').textContent=''
    q('[data-fa-wave-links]').replaceChildren()
    q('[data-fa-navigation]').replaceChildren();q('[data-fa-comparison]').replaceChildren()
  }
  const add=(parent,tag,label,data,select,detail)=>{
    const el=document.createElement(tag);el.textContent=label
    for(const [k,v] of Object.entries(data))el.dataset[k]=v
    if(select)el.addEventListener('click',()=>{
      dialog.dataset.faSelected=select;q('[data-fa-selected]').textContent=select
      const resolved=typeof detail==='function'?detail():detail
      const detailHost=q('[data-fa-detail]'),fields=document.createElement('dl')
      const labels={runId:'Run',checkpoint:'チェックポイント',instance:'Instance',time:'時刻',expected:'期待値',
        actual:'実測値',classification:'分類',logs:'ログ参照',waves:'波形参照',suggestedWindows:'確認時間範囲'}
      for(const [key,value] of Object.entries(resolved||{})){
        const name=document.createElement('dt'),description=document.createElement('dd')
        name.textContent=labels[key]||key
        description.textContent=value&&typeof value==='object'&&'state' in value?valueText(value):
          value&&typeof value==='object'?JSON.stringify(value):text(value)
        fields.append(name,description)
      }
      const raw=document.createElement('details'),summary=document.createElement('summary'),pre=document.createElement('pre')
      summary.textContent='記録の詳細';pre.textContent=JSON.stringify(resolved??{},null,2)
      raw.append(summary,pre);detailHost.replaceChildren(fields,raw)
      const links=q('[data-fa-wave-links]');links.replaceChildren()
      sourceRequest?.abort()
      const sourceOwner=sourceRequest=new AbortController()
      if(resolved?.comparisonRefs){
        const panel=document.createElement('section'),title=document.createElement('h5'),columns=document.createElement('div')
        title.textContent='原文と checker / RTL の比較'
        columns.style.cssText='display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:.6rem'
        panel.append(title,columns);links.append(panel)
        const roles=resolved.comparisonRefs
        for(const [label,ref] of [['仕様原文',roles.spec],['checker / RTL',roles.checker||roles.rtl]]){
          const col=document.createElement('div'),heading=document.createElement('strong'),preview=document.createElement('pre')
          heading.textContent=label;preview.style.cssText='overflow:auto;max-height:18rem;white-space:pre'
          col.append(heading,preview);columns.append(col)
          if(!ref){preview.textContent='根拠未登録';continue}
          preview.textContent='取得中…'
          ;(async()=>{
            try{
              const anchor=await resolveAnchor?.(ref)
              if(sourceOwner.signal.aborted)return
              if(!anchor?.artifact||!anchor.hash||!anchor.span)throw Error('原文範囲未解決')
              const s=anchor.span,endLine=Math.min(s.endLine,s.startLine+31)
              const span={...s,endLine,endColumn:endLine===s.endLine?s.endColumn:1}
              const response=await request('/api/v1/source-range-batch',{method:'POST',signal:sourceOwner.signal,
                headers:{'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
                body:JSON.stringify({snapshotId:snapshot.snapshotId,ranges:[{artifact:anchor.artifact,hash:anchor.hash,span}]})})
              const data=await response.json()
              if(sourceOwner.signal.aborted)return
              if(!response.ok||data.snapshotId!==snapshot.snapshotId||data.items?.[0]?.status!=='ok')throw Error('原文取得失敗')
              preview.textContent=data.items[0].text
              if(openSource){const jump=document.createElement('button');jump.textContent='原文へ移動'
                jump.onclick=()=>{dialog.close();openSource(anchor.artifact,s)};col.append(jump)}
            }catch(error){if(!sourceOwner.signal.aborted)preview.textContent=error.message}
          })()
        }
      }
      for(const ref of resolved?.logs||[]){
        const detail=document.createElement('details'),summary=document.createElement('summary'),preview=document.createElement('pre')
        summary.textContent='ログ原文 · '+ref;preview.style.cssText='overflow:auto;max-height:18rem;white-space:pre'
        detail.append(summary,preview);links.append(detail)
        let loaded=false
        detail.ontoggle=async()=>{
          if(!detail.open||loaded||sourceOwner.signal.aborted)return
          loaded=true;preview.textContent='取得中…'
          try{
            const anchor=await resolveAnchor?.(ref)
            if(sourceOwner.signal.aborted)return
            if(!anchor?.artifact||!anchor.hash||!anchor.span)throw Error('有効なログ範囲を解決できません。')
            const s=anchor.span, endLine=Math.min(s.endLine,s.startLine+31)
            const span={...s,endLine,endColumn:endLine===s.endLine?s.endColumn:1}
            const response=await request('/api/v1/source-range-batch',{method:'POST',signal:sourceOwner.signal,
              headers:{'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
              body:JSON.stringify({snapshotId:snapshot.snapshotId,ranges:[{artifact:anchor.artifact,hash:anchor.hash,span}]})})
            const data=await response.json()
            if(sourceOwner.signal.aborted)return
            if(!response.ok||data.snapshotId!==snapshot.snapshotId||data.items?.[0]?.status!=='ok')throw Error('ログ範囲を取得できません。')
            preview.textContent=data.items[0].text
            if(openSource){
              const jump=document.createElement('button');jump.textContent='原文を開く'
              jump.onclick=()=>{dialog.close();openSource(anchor.artifact,s)};detail.append(jump)
            }
          }catch(error){if(!sourceOwner.signal.aborted){loaded=false;preview.textContent=error.message}}
        }
      }
      for(const ref of resolved?.waves||[]){
        if(!openWave||!waveIds.has(ref))continue
        const link=document.createElement('button');link.textContent='登録VCDを開く · '+ref
        link.onclick=async()=>{
          dialog.close()
          try{
            await openWave(ref,{runId:resolved.runId,tick:resolved.time,
              range:resolved.suggestedWindows?.[0]??null,
              returnToFailure:()=>{dialog.showModal();return true}})
          }catch(error){dialog.showModal();status.textContent=error.message}
        }
        links.append(link)
      }
      record({select})
    })
    parent.append(el);return el
  }
  function paged(parent,items,render){
    const list=document.createElement('div'),nav=document.createElement('nav')
    parent.append(list,nav)
    function show(offset){
      const page=pageWindow(items,offset)
      list.replaceChildren();nav.replaceChildren()
      page.items.forEach((item,index)=>render(list,item,page.start+index))
      if(page.total<=100){nav.hidden=true;return}
      const previous=document.createElement('button'),next=document.createElement('button')
      previous.textContent='前へ';next.textContent='次へ'
      previous.disabled=page.previous===null;next.disabled=page.next===null
      previous.onclick=()=>show(page.previous);next.onclick=()=>show(page.next)
      const count=document.createElement('small')
      count.textContent=`${offset+1}–${Math.min(offset+100,page.total)} / ${page.total}`
      nav.append(previous,count,next)
    }
    show(0)
    return show
  }
  function draw(data){
    clear()
    const cols=buildColumns(data)
    const first=q('[data-fa-col="first"]')
    add(first,'p',`${cols.first.state}${cols.first.eventTime!==undefined?' t='+cols.first.eventTime:''} ${cols.first.refs.join(',')} ${cols.first.reason||''}`.trim(),
      {faFirst:cols.first.state,faFirstTime:text(cols.first.eventTime)})
    paged(first,cols.first.timeGroups,(list,group)=>{
      add(list,'p',`時刻軸 ${group.timebase||group.domain||UNKNOWN} · ${group.unit||UNKNOWN} · phase ${group.phase||UNKNOWN}`+
        ` · 最初の観測 ${group.eventTime} · ${group.mismatchRefs.join(', ')}`)
    })
    paged(first,cols.first.observations,(list,observation)=>{
      add(list,'button',`${observation.id} · ${observation.checkpoint||UNKNOWN} · t=${text(observation.time)}`,
        {faObservation:observation.id},'observation:'+observation.id,observation)
    })
    const relatedCandidates=candidatesByFailure(cols.candidates)
    const checkpointCounts=new Map()
    for(const f of cols.failures)checkpointCounts.set(f.checkpointRef,(checkpointCounts.get(f.checkpointRef)||0)+1)
    let selectedIndex=-1
    const navigation=q('[data-fa-navigation]'), comparison=q('[data-fa-comparison]')
    const previous=document.createElement('button'), next=document.createElement('button'), count=document.createElement('span')
    previous.textContent='前の FAIL';next.textContent='次の FAIL'
    navigation.append(previous,count,next)
    function selectFailure(index){
      if(index<0||index>=cols.failures.length)return
      if(Math.floor(index/100)!==Math.floor(Math.max(0,selectedIndex)/100)) showFailures(Math.floor(index/100)*100)
      selectedIndex=index
      const f=cols.failures[index]
      const fields=document.createElement('dl')
      for(const [label,value] of Object.entries({'Run':f.runId,'Checker / 義務':f.checkpointRef,
        'Instance':f.instanceRef,'時刻':f.eventTime,'観測phase':f.samplePhase,'Transaction':f.transactionId,
        '比較マスク':f.comparisonMask,'期待値':f.expected,'実測値':f.actual,'分類':f.classification})){
        const term=document.createElement('dt'),valueNode=document.createElement('dd')
        term.textContent=label;valueNode.textContent=valueText(value);fields.append(term,valueNode)
      }
      const hypotheses=document.createElement('section'),heading=document.createElement('h4')
      heading.textContent='この FAIL の原因候補';hypotheses.append(heading)
      const uniqueCheckpoint=checkpointCounts.get(f.checkpointRef)===1
      const related=relatedCandidates.get(f.eventId||'')||(uniqueCheckpoint?relatedCandidates.get(f.checkpointRef):null)||[]
      if(!related.length){const p=document.createElement('p');p.textContent='関連する原因候補は未登録です。';hypotheses.append(p)}
      for(const candidate of related){
        const detail=document.createElement('details'),summary=document.createElement('summary')
        summary.textContent=(candidate.displayLabel||'仮説')+' · '+(candidate.hypothesis||UNKNOWN)
        detail.append(summary)
        for(const [label,items] of [['依存経路',candidate.dependencyPaths],['観測不一致',candidate.observedMismatchRefs],
          ['反証',candidate.counterEvidenceRefs],['不足証拠',candidate.missingEvidenceRefs]]){
          const p=document.createElement('p');p.textContent=label+' · '+(items?.length?items.join(' / '):UNKNOWN)
          detail.append(p)
        }
        hypotheses.append(detail)
      }
      const dependencies=document.createElement('section')
      if(f.eventId&&data.sourceDigest){
        const button=document.createElement('button'),results=document.createElement('div')
        button.textContent='上流依存を探索'
        dependencies.append(button,results)
        async function explore(limit){
          dependencyRequest?.abort()
          const controller=dependencyRequest=new AbortController()
          button.disabled=true;results.textContent='依存関係を取得中…'
          try{
            const query=new URLSearchParams({snapshot:snapshot.snapshotId,profile:profileId,
              dependencyFailure:f.eventId,dependencyLimit:String(limit),sourceDigest:data.sourceDigest})
            const response=await request('/api/v1/failure-analysis?'+query,{signal:controller.signal,
              headers:{'X-SAEL-Session':snapshot.session||''}})
            const payload=await response.json()
            if(controller.signal.aborted||selectedIndex!==index||!dialog.open)return
            if(!response.ok||payload.snapshotId!==snapshot.snapshotId||payload.profileId!==profileId||
              payload.data?.sourceDigest!==data.sourceDigest)throw Error('分析版を再取得してください。')
            const result=payload.data.dependencyExploration
            results.replaceChildren()
            if(result?.status!=='ok'){results.textContent=result?.reason||'依存関係は未確認です。';return}
            const summary=document.createElement('p')
            summary.textContent='構造上の上流 '+result.paths.length+' 件 · '+
              (result.complete?'探索完了':'探索範囲に残件あり')+' · 原因は未確定'
            results.append(summary)
            paged(results,result.paths,(list,item)=>{
              const p=document.createElement('p');p.textContent=item.path.join(' ← ');list.append(p)
            })
            if(!result.complete&&limit<1000){
              const more=document.createElement('button');more.textContent='探索範囲を拡大'
              more.onclick=()=>explore(Math.min(1000,limit*2));results.append(more)
            }
          }catch(error){if(!controller.signal.aborted)results.textContent=error.message}
          finally{if(!controller.signal.aborted)button.disabled=false}
        }
        button.onclick=()=>explore(100)
      }
      dependencyRequest?.abort()
      comparison.replaceChildren(fields,hypotheses,dependencies)
      count.textContent=' '+(index+1)+' / '+cols.failures.length+' '
      previous.disabled=index===0;next.disabled=index===cols.failures.length-1
      for(const button of q('[data-fa-col="reported"]').querySelectorAll('[data-fa-index]'))
        button.setAttribute('aria-pressed',String(Number(button.dataset.faIndex)===index))
    }
    const showFailures=paged(q('[data-fa-col="reported"]'),cols.failures,(list,f,index)=>{
      const button=add(list,'button',`${f.checkpointRef} t=${text(f.eventTime)} expected ${valueText(f.expected)} actual ${valueText(f.actual)}`,
        {faFailure:f.checkpointRef,faRun:f.runId,faIndex:index},'failure:'+f.checkpointRef,
        ()=>({runId:f.runId,checkpoint:f.checkpointRef,instance:f.instanceRef??'unknown',time:f.eventTime??'unknown',
          samplePhase:f.samplePhase??'unknown',transactionId:f.transactionId??'unknown',comparisonMask:f.comparisonMask??null,
          expected:f.expected,actual:f.actual,classification:f.classification,logs:f.logAnchorRefs,waves:f.waveRefs,
          comparisonRefs:f.comparisonRefs,
          suggestedWindows:f.suggestedWindow?[f.suggestedWindow]:[]}))
      button.setAttribute('aria-pressed',String(index===selectedIndex))
      button.addEventListener('click',()=>selectFailure(index))
    })
    function navigate(index){
      if(index<0||index>=cols.failures.length)return
      selectFailure(index)
      const button=q('[data-fa-col="reported"]').querySelector(`[data-fa-index="${index}"]`)
      button?.click()
    }
    const clusters=q('[data-fa-clusters]'),clusterTitle=document.createElement('h4')
    clusterTitle.textContent='反復する観測署名 · 同一原因は未確定';clusters.append(clusterTitle)
    paged(clusters,cols.clusters,(list,group)=>{
      const detail=document.createElement('details'),summary=document.createElement('summary')
      summary.textContent=`${group.checkpointRef} · ${group.instanceRef} · ${group.indices.length} FAIL · ${group.signature.slice(0,8)}`
      detail.append(summary)
      let loaded=false
      detail.ontoggle=()=>{
        if(!detail.open||loaded)return
        loaded=true
        paged(detail,group.indices,(parent,index)=>{
          const b=document.createElement('button');b.textContent=`#${index+1} · t=${text(cols.failures[index]?.eventTime)}`
          b.onclick=()=>navigate(index);parent.append(b)
        })
      }
      list.append(detail)
    })
    previous.onclick=()=>navigate(selectedIndex-1);next.onclick=()=>navigate(selectedIndex+1)
    previous.disabled=true;next.disabled=!cols.failures.length
    count.textContent=cols.failures.length?' 未選択 / '+cols.failures.length+' ':' FAIL 記録なし '
    paged(q('[data-fa-col="candidates"]'),cols.candidates,(list,c)=>add(list,'button',`${c.id||c.hypothesis} ${c.displayLabel} (${c.displayState})`,
      {faCandidate:c.id||c.hypothesis,faState:c.displayState},'candidate:'+(c.id||c.hypothesis),c))
    paged(q('[data-fa-prior]'),cols.prior,(list,f)=>add(list,'p',`履歴 ${f.runId} ${f.checkpointRef} expected ${valueText(f.expected)} actual ${valueText(f.actual)}`,
      {faPrior:f.runId+':'+f.checkpointRef}))
    paged(q('[data-fa-ranges]'),cols.ranges,(list,r)=>add(list,'p',`波形範囲 ${r.runId} ${r.start}-${r.end}`,{faRange:`${r.start}-${r.end}`}))
    paged(q('[data-fa-excluded-list]'),cols.excluded,(list,e,i)=>add(list,'p',`除外 ${e.id||e.checkpointRef||i}`,{faExcluded:e.id||e.checkpointRef||String(i)}))
  }
  async function load(){
    activeRequest?.abort()
    const controller=activeRequest=new AbortController(),ticket=++generation
    clear()
    const query=new URLSearchParams({snapshot:snapshot.snapshotId,profile:profileId})
    const tp=q('[data-fa-target-profile]').value.trim(),ts=q('[data-fa-target-snapshot]').value.trim()
    if(tp)query.set('targetProfile',tp)
    if(ts)query.set('targetSnapshot',ts)
    status.textContent='取得中…'
    try{
      const response=await request('/api/v1/failure-analysis?'+query,{signal:controller.signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      if(ticket!==generation||controller.signal.aborted)return
      if(!response.ok)throw new Error(response.status===409?'スナップショットを再読込してください':'取得できません')
      const payload=await response.json()
      if(ticket!==generation||controller.signal.aborted)return
      if(payload.snapshotId!==snapshot.snapshotId||payload.profileId!==profileId)throw new Error('版またはprofileが一致しません')
      const data=payload.data
      status.dataset.faStatus=data.status
      if(data.status!=='ok'){status.textContent=`${data.status}: ${data.reason||''}`;record({load:data.status});return}
      status.textContent=`完了 (${data.provenance||'unspecified'})`
      draw(data)
      record({load:'ok',failures:data.reportedFailures.length})
    }catch(error){
      if(ticket!==generation||controller.signal.aborted)return
      status.textContent=error.message;record({error:error.message})
    }
  }
  let recordedRequest=null,recordedContext=''
  const compared=new Map()
  function drawComparison(){
    const rows=[...compared.values()]
    const target=q('[data-run-compare]');target.replaceChildren()
    q('[data-compare-swap]').disabled=rows.length!==2
    for(const [index,r] of rows.entries()){
      const p=document.createElement('p')
      p.textContent=[index?'新':'旧',r.runId,r.recordId,r.status,r.freshness,r.provenance].join(' · ')
      target.append(p)
    }
    const result=compareCheckpointResults(...rows),note=document.createElement('p')
    note.textContent=rows.length!==2?'比較対象を2件選択してください。':
      ({pass_recorded:'新RunにPASS記録あり。旧原因の修正は未確定。',
        fail_recorded:'新RunにもFAIL記録あり。原因の同一性は未確定。',
        unresolved:'解消は未確認。',different_target:'異なるチェックポイントのため解消を比較できません。',
        unknown:'比較条件を確認してください。'}[result.state])
    target.append(note)
    if(rows.length===2){
      const detail=document.createElement('pre')
      detail.textContent=JSON.stringify({conditions:result.conditions,review:result.reasons},null,2)
      target.append(detail)
    }
  }
  q('[data-compare-swap]').onclick=()=>{
    const rows=[...compared.entries()].reverse();compared.clear()
    for(const [key,value] of rows)compared.set(key,value)
    drawComparison()
  }
  drawComparison()
  q('[data-compare-clear]').onclick=()=>{compared.clear();drawComparison();
    for(const box of dialog.querySelectorAll('[data-run-choice]'))box.checked=false}
  async function recordedFailures(offset=0,focusIndex=null,failOnly=true){
    const pattern=q('[data-pattern]').value.trim(),checkpoint=q('[data-checkpoint]').value.trim()
    const message=q('[data-recorded-status]'),list=q('[data-recorded-list]')
    recordedRequest?.abort()
    const controller=recordedRequest=new AbortController()
    list.replaceChildren();q('[data-recorded-groups]').replaceChildren()
    if(![pattern,checkpoint].every(id=>/^[A-Z][A-Z0-9_-]{0,159}$/.test(id))){
      message.textContent='有効な ID を入力してください。';return
    }
    const context=JSON.stringify([pattern,checkpoint])
    if(context!==recordedContext){recordedContext=context;compared.clear();drawComparison()}
    message.textContent='登録証跡を取得中…'
    try{
      const params=new URLSearchParams({checkpoint,start:String(offset),size:'20'})
      if(failOnly){params.set('filter','fail');params.set('compact','1')}
      const response=await request('/api/browse/'+snapshot.snapshotId+'/checkpoint-evidence/'+pattern+'?'+params,
        {signal:controller.signal})
      if(!response.ok)throw Error('対象または証跡を取得できません。')
      const page=await response.json()
      if(controller.signal.aborted)return
      message.textContent=(failOnly?'FAIL ':'全結果 ')+page.total+' 件 / 全 '+page.allCount+' 件。原因は未確定です。'
      const groups=q('[data-recorded-groups]')
      if(page.failureGroups?.total){
        const groupRequest=async(start,group)=>{
          const query=new URLSearchParams({checkpoint,start:String(start),size:'20',filter:'fail',group})
          const response=await request('/api/browse/'+snapshot.snapshotId+'/checkpoint-evidence/'+pattern+'?'+query,
            {signal:controller.signal,headers:{'X-SAEL-Session':snapshot.session||''}})
          if(!response.ok)throw Error('候補群を取得できません。')
          const value=await response.json()
          if(controller.signal.aborted)throw Error('取得を中止しました。')
          return value
        }
        const pager=(host,start,total,load)=>{
          const nav=document.createElement('nav')
          for(const [label,offset,disabled] of [['前へ',Math.max(0,start-20),start===0],['次へ',start+20,start+20>=total]]){
            const b=document.createElement('button');b.textContent=label;b.disabled=disabled
            b.onclick=()=>load(offset).catch(error=>{if(!controller.signal.aborted)message.textContent=error.message})
            nav.append(b)
          }
          host.append(nav)
        }
        const members=async(host,signature,start)=>{
          const value=await groupRequest(start,signature);host.replaceChildren()
          for(const index of value.indices){
            const b=document.createElement('button');b.textContent='FAIL #'+(index+1)
            b.onclick=()=>recordedFailures(Math.floor(index/20)*20,index,true);host.append(b)
          }
          pager(host,start,value.total,n=>members(host,signature,n))
        }
        const groupList=async start=>{
          const value=await groupRequest(start,'all');groups.replaceChildren()
          const title=document.createElement('h4');title.textContent='同じ記録理由・入力の候補群 · '+value.total+' 群';groups.append(title)
          for(const group of value.items){
            const detail=document.createElement('details'),summary=document.createElement('summary'),body=document.createElement('div')
            summary.textContent=group.reason+' · '+group.count+' 件';detail.append(summary,body)
            let loaded=false
            detail.ontoggle=async()=>{
              if(!detail.open||loaded)return
              loaded=true
              try{await members(body,group.signature,0)}catch(error){loaded=false;if(!controller.signal.aborted)body.textContent=error.message}
            }
            groups.append(detail)
          }
          pager(groups,start,value.total,groupList)
        }
        await groupList(0)
      }
      for(const [local,item] of page.items.entries()){
        const row=document.createElement('article'),title=document.createElement('strong'),detail=document.createElement('p')
        title.textContent=item.runId+' · '+item.status+' · '+item.freshness+' · '+item.provenance
        detail.textContent=item.reason||'理由未記録'
        row.append(title,detail)
        const auditLabel=checkpointAuditLabel(item.resultAudit)
        if(auditLabel){
          const audit=document.createElement('details'),summary=document.createElement('summary')
          summary.textContent=auditLabel;audit.append(summary,renderEvidenceAudit(item));row.append(audit)
        }
        const label=document.createElement('label'),box=document.createElement('input')
        box.type='checkbox';box.dataset.runChoice='';box.checked=compared.has(item.recordId)
        box.onchange=()=>{
          if(box.checked&&compared.size>=2){box.checked=false;message.textContent='比較は2件まで選択できます。';return}
          if(box.checked)compared.set(item.recordId,item);else compared.delete(item.recordId)
          drawComparison()
        }
        label.append(box,document.createTextNode(' 条件比較に選択'));row.append(label)
        if(openSource&&item.artifactId&&item.span){
          const link=document.createElement('button');link.textContent='記録原文を開く'
          link.onclick=()=>{dialog.close();openSource(item.artifactId,item.span)}
          row.append(link)
        }
        if(failOnly&&item.status==='fail'){
          const link=document.createElement('button'),detail=document.createElement('div')
          link.textContent='登録済み再検証対象を照合'
          link.onclick=async()=>{
            link.disabled=true;detail.textContent='照合中…'
            try{
              const query=new URLSearchParams({snapshot:snapshot.snapshotId,profile:profileId})
              const response=await request('/api/v1/regression-management?'+query,
                {signal:controller.signal,headers:{'X-SAEL-Session':snapshot.session||''}})
              if(!response.ok)throw Error('回帰管理を取得できません。')
              const body=await response.json()
              if(controller.signal.aborted)return
              const matches=regressionHandoffs(body.data??body,{snapshotId:snapshot.snapshotId,profileId,
                runId:item.runId,pattern,checkpoint})
              detail.replaceChildren()
              if(!matches.length)detail.textContent='このRunとチェックポイントに一致する計画は未確認です。'
              for(const match of matches){
                const p=document.createElement('p')
                p.textContent=[match.batchId,match.attemptId,match.target.testRef,'seed '+match.target.seed,
                  '実行は未要求'].join(' · ');detail.append(p)
                const exportButton=document.createElement('button');exportButton.textContent='再検証対象を引継ぎ出力'
                exportButton.onclick=()=>{
                  const blob=new Blob([JSON.stringify({kind:'failure-retest-handoff',...match},null,2)],
                    {type:'application/json'})
                  const url=URL.createObjectURL(blob),a=document.createElement('a')
                  a.href=url;a.download='failure-retest-handoff.json';a.click()
                  setTimeout(()=>URL.revokeObjectURL(url),1000)
                }
                detail.append(exportButton)
              }
            }catch(error){if(!controller.signal.aborted)detail.textContent=error.message}
            finally{link.disabled=false}
          }
          row.append(link,detail)
        }
        list.append(row)
        if(offset+local===focusIndex){row.tabIndex=-1;row.focus()}
      }
      const nav=document.createElement('nav')
      for(const [label,start,disabled] of [['前へ',Math.max(0,offset-20),offset===0],['次へ',offset+20,offset+20>=page.total]]){
        const b=document.createElement('button');b.textContent=label;b.disabled=disabled
        b.onclick=()=>recordedFailures(start,null,failOnly);nav.append(b)
      }
      list.append(nav)
    }catch(error){if(!controller.signal.aborted)message.textContent=error.message}
  }
  q('[data-recorded-form]').onsubmit=e=>{e.preventDefault();recordedFailures()}
  q('[data-recorded-all]').onclick=()=>recordedFailures(0,null,false)
  q('[data-fa-load]').addEventListener('click',load)
  q('[data-close]').addEventListener('click',()=>dialog.close())
  dialog.addEventListener('close',()=>{generation++;activeRequest?.abort();activeRequest=null;recordedRequest?.abort();sourceRequest?.abort()})
  button.addEventListener('click',()=>dialog.showModal?.())
  return {load}
}
