import {checkpointTable} from './regression-checkpoints.mjs'

const EXEC=['queued','running','completed','infra_error','timeout','canceled','not_run']
const SECRET_KEY=/(token|secret|password|passwd|apikey|api_key|credential|auth|access[-_]?key)/i
const SECRET_WORD='(?:token|secret|password|passwd|api[-_]?key|credential|auth|access[-_]?key)'
const SECRET_ARG=new RegExp(`^([+-]{1,2}[^=\\s]*${SECRET_WORD}[^=\\s]*)(=(.*))?$`,'i')
const SECRET_KV=new RegExp(`^([^=\\s:]*${SECRET_WORD}[^=\\s:]*)=(.*)$`,'i')
const SECRET_HEADER_VALUE=/((?:proxy-)?authorization|cookie|x-api-key)(\s*:\s*)[\s\S]*$/i
const SECRET_URL_USERINFO=/(\/\/[^\/\s:@]+:)[^\/\s@]+@/g
const TIMESTAMP=/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})$/

export const targetKey=a=>[a.testRef,a.profileId,a.seed].map(v=>v==null?'unknown':String(v)).join('|')

export function executionStatus(a){
  return EXEC.includes(a?.executionStatus)?a.executionStatus:'unknown'
}

// Recorded checkpoint outcomes and the evidence for non-vacuous checking
// are independent. Never infer zero from a missing counter or a clean exit.
const comparisonFields=[
  ['comparedCount','比較件数','positive'],
  ['uncomparedAtEnd','終了時の未比較','zero'],
  ['checkersEvaluated','Checker 判定あり',true],
  ['disabledChecks','無効化された検査あり',false],
  ['timedOut','タイムアウト',false]
]
export function comparisonAudit(attempt){
  const checks=comparisonFields.map(([key,label,expected])=>{
    const value=attempt?.[key]
    const valid=typeof expected==='boolean'?typeof value==='boolean':Number.isSafeInteger(value)&&value>=0
    const ok=valid&&(expected==='positive'?value>0:expected==='zero'?value===0:value===expected)
    return {key,label,value:valid?value:null,state:value==null?'missing':!valid?'invalid':ok?'recorded':'warning'}
  })
  const state=checks.some(c=>c.state==='warning'||c.state==='invalid')?'要確認':
    checks.some(c=>c.state==='missing')?'記録不足':'確認項目の記録あり'
  return {state,checks}
}

function comparisonAuditPanel(attempt,node){
  const audit=comparisonAudit(attempt)
  const section=node('section',''),table=node('table','')
  section.dataset.attemptDetail=''
  table.append(node('caption','比較の実施状況 · '+audit.state))
  for(const check of audit.checks){
    const row=node('tr','')
    const value=check.state==='missing'?'未記録':check.state==='invalid'?'記録形式不正':
      typeof check.value==='boolean'?(check.value?'はい':'いいえ'):String(check.value)
    row.append(node('th',check.label),node('td',value),
      node('td',check.state==='recorded'?'記録あり':check.state==='missing'?'未確認':'要確認'))
    table.append(row)
  }
  section.append(table,node('small','各試行の記録を個別に表示しています。刺激受理・観測・マスクの適用と検証義務の充足は別途確認してください。'))
  return section
}

function attemptLabel(attempt,status){
  const label=displayVerdict(status)
  if(status!=='pass'&&status!=='incomplete')return label
  const audit=comparisonAudit(attempt)
  return status==='pass'||audit.state==='要確認'?label+' · 比較証跡 '+audit.state:label
}

export function verdict(a){
  const st=executionStatus(a)
  if(st==='unknown')return 'unknown'
  if(st!=='completed')return st
  if(!['tool','simulation','actual'].includes(String(a.provenance||'').toLowerCase())||!a.runId||
    a.synthetic===true||(a.freshness!=null&&a.freshness!=='current')||(a.evidence!=null&&a.evidence!=='CURRENT'))return 'incomplete'
  if(a.compileOk===false)return 'compile_failure'
  if(a.compileOk!==true)return 'unknown'
  const cps=a.checkpoints
  if(!Array.isArray(cps)||!cps.length)return 'incomplete'
  if(cps.some(c=>c?.status==='fail'))return 'fail'
  if(cps.some(c=>c?.status!=='pass'||typeof c.id!=='string'||!c.id.trim()))return 'incomplete'
  if(!Array.isArray(a.requiredCheckpointIds)||!a.requiredCheckpointIds.length)return 'incomplete'
  {
    const seen=new Set(cps.map(c=>c.id))
    if(seen.size!==cps.length||a.requiredCheckpointIds.some(id=>!seen.has(id)))return 'incomplete'
  }
  if(a.timedOut===true)return 'timeout'
  if(comparisonAudit(a).checks.some(c=>c.state!=='recorded'))return 'incomplete'
  return a.exitCode===0?'pass':'unknown'
}

export function startMillis(a){
  const s=a?.start
  if(typeof s!=='string'||!TIMESTAMP.test(s))return null
  const t=Date.parse(s)
  return Number.isNaN(t)?null:t
}

export function buildBatchView(batch){
  const rows=new Map()
  function target(t){
    const {testRef,profileId,seed,compileDigest,runOptionsDigest}=t
    const key=JSON.stringify([testRef,profileId,seed,compileDigest,runOptionsDigest])
    if(!rows.has(key))rows.set(key,{key,testRef,profileId,seed,compileDigest,runOptionsDigest,attempts:[]})
    return rows.get(key)
  }
  for(const a of batch?.attempts||[])target(a).attempts.push(a)
  for(const t of batch?.requiredTargets||[])target(t)
  const out=[...rows.values()].map(r=>{
    const timed=r.attempts.map(a=>({a,time:startMillis(a)}))
    const known=timed.every(t=>t.time!==null)
    if(known)timed.sort((x,y)=>x.time-y.time)
    const ordered=known&&timed.at(-1)?.time!==timed.at(-2)?.time
    const attempts=timed.map(t=>t.a)
    const history=attempts.map(a=>({attemptId:a.attemptId,runId:a.runId??null,retryOf:a.retryOf??null,
      executionStatus:executionStatus(a),verdict:verdict(a),start:a.start??null,end:a.end??null}))
    const latest=attempts[attempts.length-1]
    const firstFailIndex=history.findIndex(h=>h.verdict==='fail')
    const firstFail=history[firstFailIndex]
    const firstFailKnown=known&&firstFail&&
      !history.some((h,i)=>i!==firstFailIndex&&h.verdict==='fail'&&timed[i].time===timed[firstFailIndex].time)
    return {...r,attempts,history,latestAttemptId:latest&&ordered?latest.attemptId:null,
      latestVerdict:!latest?'not_run':ordered?history.at(-1).verdict:'unknown',
      failCount:history.reduce((n,h)=>n+Number(h.verdict==='fail'),0),
      firstFailAttemptId:firstFailKnown?firstFail.attemptId:null}
  })
  return {batchId:batch?.id??null,rows:out}
}

export function checkpointDetail(attempt){
  const cps=Array.isArray(attempt?.checkpoints)?attempt.checkpoints:null
  return {
    checkpoints:cps?cps.map(c=>({id:c?.id,status:c?.status??'unknown'})):'unavailable',
    log:attempt?.logRef??'unavailable',
    waveform:attempt?.waveRef??'unavailable'
  }
}

// Export the selected run's recorded evidence without command arguments or environment.
// An imported attempt remains an imported record and cannot approve an obligation.
function handoffStatus(attempt,{snapshotId,profileId}){
  if(!attempt||!attempt.runId||!attempt.attemptId||!snapshotId||!profileId||
    attempt.snapshotId!==snapshotId||attempt.profileId!==profileId)
    return {available:false,reason:'実行 ID または snapshot / profile を確認できません。'}
  return {available:true}
}

export function resultHandoff(attempt,{snapshotId,profileId}={}){
  const status=handoffStatus(attempt,{snapshotId,profileId})
  if(!status.available)return status
  const checkpoints=Array.isArray(attempt.checkpoints)?attempt.checkpoints.map(c=>({
    id:c?.id??null,status:c?.status??'unknown',checkerId:c?.checkerId??null,
    coverageId:c?.coverageId??null,patternId:c?.patternId??null
  })):null
  const versions=Object.fromEntries(CONFIG.map(k=>[k,attempt[k]??null]))
  const missing=CONFIG.filter(k=>versions[k]==null)
  return {available:true,package:{kind:'VerificationResultHandoff',runId:attempt.runId,
    attemptId:attempt.attemptId,testRef:attempt.testRef??null,seed:attempt.seed??null,
    snapshotId,profileId,versions,executionStatus:executionStatus(attempt),
    derivedVerdict:verdict(attempt),comparisonAudit:comparisonAudit(attempt),provenance:attempt.provenance??'unknown',
    checkpoints,logRef:attempt.logRef??null,waveRef:attempt.waveRef??null,
    missingVersions:missing,approval:'unreviewed'}}
}

const CONFIG=['rtlHash','specHash','verifHash','snapshotId','compileDigest','runOptionsDigest','toolVersion']

export function compareRuns(latest,baseline){
  if(!latest||!baseline)return {state:'unknown',reason:'run missing',differences:[]}
  if(latest.runId&&latest.runId===baseline.runId)return {state:'same_run',differences:[]}
  if(['testRef','profileId','seed'].some(k=>latest[k]!==baseline[k]))return {state:'different_target',differences:['target']}
  const differences=[],unknown=[]
  for(const f of CONFIG){
    if(![latest[f],baseline[f]].every(v=>typeof v==='string'&&v.trim())){unknown.push(f);continue}
    if(latest[f]!==baseline[f])differences.push(f)
  }
  const state=differences.length?'cross_version':unknown.length?'unknown_config':'same_config'
  return {state,differences,unknown,
    latestVerdict:verdict(latest),baselineVerdict:verdict(baseline),
    notice:state==='cross_version'?'異版比較: '+differences.join(', ')+' が異なる':''}
}

export function preferredBaseline(latest,candidates){
  if(!latest?.runId)return null
  return (candidates||[]).find(c=>c.runId&&c.runId!==latest.runId&&compareRuns(latest,c).state==='same_config')||null
}

const STATE_LABEL={same_config:'同一構成',cross_version:'異版',unknown_config:'構成不明',different_target:'別ターゲット',same_run:'同一 run',unknown:'未判定'}

export function displayVerdict(v){
  return v==='unknown'?'未判定（unknown）':String(v)
}

export function baselineOptions(latest,attempts){
  return (attempts||[]).filter(a=>a.attemptId!==latest?.attemptId).map(a=>{
    const state=compareRuns(latest,a).state
    return {attemptId:a.attemptId,state,label:`${a.attemptId} / ${a.runId??'run なし'} / ${STATE_LABEL[state]}`}
  })
}

export function comparisonLines(latest,base){
  const c=compareRuns(latest,base)
  const explain={same_config:'同一構成の比較です。',cross_version:c.notice,
    unknown_config:'構成を確認できないため、同一構成とは判定しません。',
    different_target:'別ターゲットの比較です。',same_run:'同一 run です。',unknown:'比較できません。'}[c.state]
  return [`最新: ${latest.attemptId} (${latest.runId??'run なし'}) ${displayVerdict(verdict(latest))}`,
    `基準: ${base.attemptId} (${base.runId??'run なし'}) ${displayVerdict(verdict(base))}`,explain]
}

export function reproText(attempt){
  const r=reproCommand(attempt)
  return r.available?`版: ${r.version}\n${r.text}`:'再現コマンドを確認できません。'
}

export function reproCommand(attempt){
  const c=attempt?.command
  if(!c||!Array.isArray(c.argv))return {available:false,reason:'command unavailable'}
  const argv=[];let hide=false
  for(const raw of c.argv){
    if(hide){argv.push('***');hide=false;continue}
    const s=String(raw).replace(SECRET_URL_USERINFO,'$1***@')
    const m=SECRET_ARG.exec(s),kv=SECRET_KV.exec(s)
    if(SECRET_HEADER_VALUE.test(s))argv.push(s.replace(SECRET_HEADER_VALUE,'$1$2***'))
    else if(m){
      if(m[2]!==undefined)argv.push(m[1]+'=***')
      else{argv.push(s);hide=true}
    }else if(kv)argv.push(kv[1]+'=***')
    else argv.push(s)
  }
  const env={}
  for(const [k,v] of Object.entries(c.env||{}))env[k]=SECRET_KEY.test(k)?'***':String(v)
  return {available:true,argv,env,version:c.version??'unknown',
    text:argv.map(a=>/[\s"']/.test(a)?JSON.stringify(a):a).join(' ')}
}

const NAV_ENDS=[['spec','anchorRef'],['code','codeRef'],['evidence','runId']]

export function navigationEnds(attempt){
  return NAV_ENDS.map(([kind,key])=>({kind,ref:attempt?.[key]}))
    .filter(e=>typeof e.ref==='string'&&e.ref.trim()!=='')
}

export function navigationEdges(attempt){
  const ends=navigationEnds(attempt)
  return ends.flatMap(a=>ends.filter(b=>b!==a).map(b=>({source:a,target:b})))
}

export function resolveNavigation(attempt,isKnownRef){
  const edges=navigationEdges(attempt)
  return {links:edges.filter(e=>isKnownRef(e.source.ref)&&isKnownRef(e.target.ref)),
    unresolved:[...new Set(edges.map(e=>e.target.ref).filter(r=>!isKnownRef(r)))]}
}

export function navigationTargets(detail,isKnownRef=()=>true){
  const seen=new Set(),targets=[]
  for(const t of [...detail.forward.map(e=>e.target),...detail.back.map(e=>e.source)]){
    const key=t.kind+'\n'+t.ref
    if(t.ref===detail.from.ref||seen.has(key)||!isKnownRef(t.ref))continue
    seen.add(key);targets.push(t)
  }
  return targets
}

export function regressionGroups(rows){
  const groups=new Map([['すべて',rows]])
  for(const row of rows){
    let label=row.latestVerdict
    if(label==='pass'&&comparisonAudit(row.attempts.at(-1)).checks.some(c=>c.state==='missing'))
      label='pass（比較証跡不足）'
    if(!groups.has(label))groups.set(label,[])
    groups.get(label).push(row)
  }
  return groups
}

function attemptHistory(host,row,node,inspect,openEvidence){
  const {attempts,history}=row
  const latest=row.latestAttemptId==null?null:attempts.at(-1)
  const first=row.firstFailAttemptId==null?-1:attempts.findIndex(a=>a.attemptId===row.firstFailAttemptId)
  let base=latest?preferredBaseline(latest,attempts):null
  if(first>=0&&latest&&compareRuns(latest,attempts[first]).state==='same_config')base=attempts[first]
  const actions=node('div',''),entries=node('div',''),comparison=node('div','')
  entries.className='regression-attempts'
  const details=node('details',''),summary=node('summary','')
  details.append(summary,entries)
  host.append(actions,details,comparison)
  let selected=null
  function compare(){
    comparison.replaceChildren()
    if(!latest){comparison.textContent='開始時刻または ID が不明のため最新の実行を特定できません。';return}
    if(!base){comparison.textContent='履歴で基準を指定すると最新の実行と比較できます。';return}
    const info=compareRuns(latest,base)
    comparison.append(node('pre',comparisonLines(latest,base).join('\n')))
    if(info.differences.length||info.unknown?.length){
      const table=node('table',''),head=node('tr','')
      for(const label of ['構成','基準','最新'])head.append(node('th',label))
      table.append(head)
      for(const k of [...info.differences,...(info.unknown||[])]){
        const tr=node('tr','')
        tr.append(node('td',k),node('td',base[k]??'未記録'),node('td',latest[k]??'未記録'))
        table.append(tr)
      }
      comparison.append(table)
    }
    comparison.append(checkpointTable(latest,base,node,openEvidence))
  }
  function page(start){
    entries.replaceChildren()
    const end=Math.min(attempts.length,start+25)
    summary.textContent='試行履歴と比較基準の選択 · '+(start+1)+'–'+end+' / '+attempts.length
    if(attempts.length>25){
      const prev=node('button','前の試行'),next=node('button','次の試行')
      prev.disabled=!start;next.disabled=end===attempts.length
      prev.onclick=()=>page(start-25);next.onclick=()=>page(end)
      entries.append(prev,next)
    }
    for(let i=start;i<end;i++){
      const a=attempts[i],line=node('div','')
      const entry=node('button',(a===latest?'[最新] ':'')+(a.attemptId??'ID なし')+' / '+(a.runId??'run なし')+' / '+attemptLabel(a,history[i].verdict))
      entry.setAttribute('aria-pressed',String(selected===a))
      entry.onclick=()=>select(i)
      line.append(entry)
      if(latest&&latest!==a){
        const info=compareRuns(latest,a)
        const pick=node('button','基準に指定 · '+STATE_LABEL[info.state])
        pick.disabled=info.state==='same_run'
        pick.setAttribute('aria-pressed',String(base===a))
        pick.onclick=()=>{base=a;compare();select(attempts.length-1);details.open=false}
        line.append(pick)
      }
      entries.append(line)
    }
  }
  function select(i){
    selected=attempts[i]
    page(Math.floor(i/25)*25)
    comparison.hidden=!!latest&&selected!==latest
    inspect(selected,selected!==latest||!base)
  }
  if(first>=0){
    const firstButton=node('button','初回 FAIL · '+row.firstFailAttemptId)
    firstButton.onclick=()=>select(first);actions.append(firstButton)
  }else if(row.failCount)actions.append(node('span','初回 FAIL の順序は未確定 '))
  if(latest){
    const current=node('button','最新 · '+latest.attemptId)
    current.onclick=()=>select(attempts.length-1);actions.append(current)
  }
  compare()
  if(latest)select(attempts.length-1)
  else{details.open=true;page(0)}
}

// Imported batches are inspected locally. Opening a batch never starts a runner.
export function setupRegressionManagement(button,{request=fetch,snapshot,currentSnapshot=()=>snapshot.snapshotId,isKnownRef=null,openEvidence=null,openArtifact=null}){
  const dialog=document.createElement('dialog');dialog.className='decision-preview regression-manager'
  dialog.style.cssText='width:min(1100px,94vw);max-height:90vh;overflow:auto'
  dialog.setAttribute('aria-label','Regression 管理')
  dialog.innerHTML='<header><strong>Regression 管理</strong><button data-close>閉じる</button></header>'+
    '<p>版固定された batch JSON をローカルで閲覧します。</p>'+
    '<button data-reload>登録済み実行を取得</button> <select data-batches aria-label="登録済み Batch"></select>'+
    '<label>Batch JSON <input type="file" accept=".json,application/json" data-file></label>'+
    '<p role="status" data-status></p><div data-filters role="group" aria-label="最新結果で絞り込み"></div>'+
    '<div class="regression-split"><div data-rows></div><div data-detail></div></div>'
  document.body.append(dialog)
  const $=k=>dialog.querySelector('[data-'+k+']')
  const node=(tag,text)=>{const n=document.createElement(tag);n.textContent=text;return n}
  let generation=0
  let active=null,registered=[],registeredSnapshot=null,returnTo=null
  $('close').onclick=()=>dialog.close()
  dialog.addEventListener('close',()=>{generation++;active?.abort()})
  function clearBatch(){
    returnTo=null
    $('filters').replaceChildren();$('rows').replaceChildren();$('detail').replaceChildren();$('status').textContent=''
  }
  function renderBatch(batch,asked,registeredSource=false){
    clearBatch()
      if(batch.snapshotId!==asked||batch.profileId!==snapshot.profileId)throw Error('snapshot / profile が一致しません。')
      if(!Array.isArray(batch.attempts)||!Array.isArray(batch.requiredTargets))throw Error('attempts / requiredTargets が必要です。')
      const attempts=new Set(),runs=new Set()
      for(const items of [batch.attempts,batch.requiredTargets])for(const a of items){
        if(!a||a.profileId!==snapshot.profileId)throw Error('異なる profile の項目があります。')
        if(a.snapshotId!=null&&a.snapshotId!==asked)throw Error('異なる snapshot の項目があります。')
        if(items!==batch.attempts)continue
        if(!a.attemptId||attempts.has(a.attemptId)||a.runId&&runs.has(a.runId))throw Error('試行 ID の欠落、または試行・実行 ID の重複があります。')
        attempts.add(a.attemptId)
        if(a.runId)runs.add(a.runId)
      }
      const view=buildBatchView(batch)
      $('status').textContent=`${registeredSource?'登録済み':'ローカル JSON'} · ${batch.id??'batch'} / ${view.rows.length} targets / ${snapshot.profileId} / ${asked}`
      const groups=regressionGroups(view.rows)
      const failed=view.rows.filter(row=>row.failCount)
      if(failed.length)groups.set('FAIL 履歴あり',failed)
      let selected='すべて'
      for(const [label,items] of groups){
        const filter=node('button',displayVerdict(label)+' ('+items.length+')')
        filter.setAttribute('aria-pressed',String(label===selected))
        filter.onclick=()=>{
          selected=label
          for(const btn of $('filters').children)btn.setAttribute('aria-pressed',String(btn===filter))
          showRows(0)
        }
        $('filters').append(filter)
      }
      function showRows(start){
      const rows=groups.get(selected)
      $('rows').replaceChildren()
      $('rows').scrollTop=0
      $('detail').replaceChildren(node('p','左の対象を選択すると、試行履歴と検証結果を表示します。'))
      for(const row of rows.slice(start,start+100)){
        const b=node('button',`${row.testRef} · ${row.profileId} · seed ${row.seed} · 最新: ${attemptLabel(row.attempts.at(-1),row.latestVerdict)}`)
        if(row.failCount)b.append(node('small',' · FAIL 履歴 '+row.failCount+' 件'))
        const config='compile '+(row.compileDigest??'未記録')+' / options '+(row.runOptionsDigest??'未記録')
        b.title=config
        b.style.display='block';b.onclick=()=>{
          $('rows').querySelector('[aria-current]')?.removeAttribute('aria-current')
          b.setAttribute('aria-current','true')
          const heading=node('h3',row.testRef+' · seed '+row.seed+' · Attempt 履歴')
          heading.tabIndex=-1
          $('detail').replaceChildren(heading,node('p',config))
          heading.focus()
          if(!row.attempts.length){$('detail').append(node('p','実行履歴なし'));return}
          const evidence=registeredSource&&openEvidence?(host,pattern,checkpoint)=>{
            if(asked!==currentSnapshot()){host.textContent='版が変わりました。再読込してください。';return}
            openEvidence(host,pattern,checkpoint)
          }:null
          attemptHistory($('detail'),row,node,(a,single)=>{
              const panel=node('section','')
              panel.append(node('p','実行状態 '+executionStatus(a)+' · 出所 '+(a.provenance??'不明')+' · 再試行元 '+(a.retryOf??'なし')),
                node('p','開始 '+(a.start??'未記録')+' · 終了 '+(a.end??'未記録')+' · 終了コード '+(a.exitCode??'未記録')))
              if(a.evidenceBinding==='incomplete')panel.append(node('p',
                '実行対象との照合が未完了 · 確認項目 '+(a.incompleteBindingFields||[]).join(' / ')+
                ' · manifestを確認してください。チェックポイントは現行証跡に含めていません。'))
              for(const [kind,label,ref] of [['log','ログ',a.logRef],['wave','波形',a.waveRef]]){
                const line=node('div',label+' · '+(ref??'未記録')+' ')
                if(registeredSource&&openArtifact&&typeof ref==='string'&&ref){
                  const jump=node('button','登録'+label+'を開く')
                  jump.onclick=async()=>{
                    jump.disabled=true
                    const valid=()=>jump.isConnected&&dialog.open&&asked===currentSnapshot()
                    try{
                      if(!valid()||!await openArtifact(kind,ref,valid))throw Error('この版の登録'+label+'を特定できません。')
                      if(!valid())return
                      returnTo={asked,profileId:snapshot.profileId,jump,top:$('detail').scrollTop}
                      dialog.close()
                    }catch(error){if(jump.isConnected)$('status').textContent=error.message}
                    finally{jump.disabled=false}
                  }
                  line.append(jump)
                }
                panel.append(line)
              }
              $('detail').querySelectorAll('[data-attempt-detail]').forEach(el=>el.remove())
              const title=node('h4','選択中 · '+a.attemptId+' / '+(a.runId??'run なし')+' · '+attemptLabel(a,verdict(a)))
              title.dataset.attemptDetail=''
              $('detail').append(title)
              if(single){
                const table=checkpointTable(a,null,node,evidence)
                table.dataset.attemptDetail=''
                $('detail').append(table)
              }
              const repro=node('pre',reproText(a));repro.dataset.attemptDetail='';repro.dataset.repro=''
              panel.dataset.attemptDetail='';$('detail').append(comparisonAuditPanel(a,node),repro,panel)
              const transfer=handoffStatus(a,{snapshotId:currentSnapshot(),profileId:snapshot.profileId})
              const exportButton=node('button','結果画面への引継ぎを出力')
              exportButton.disabled=!transfer.available
              if(!transfer.available)exportButton.title=transfer.reason
              exportButton.dataset.attemptDetail=''
              exportButton.onclick=()=>{
                const latest=resultHandoff(a,{snapshotId:currentSnapshot(),profileId:snapshot.profileId})
                if(!latest.available){$('status').textContent=latest.reason;return}
                const url=URL.createObjectURL(new Blob([JSON.stringify(latest.package,null,2)],{type:'application/json'}))
                const link=document.createElement('a');link.href=url;link.download='verification-result-handoff.json';link.click()
                setTimeout(()=>URL.revokeObjectURL(url),1000)
              }
              $('detail').append(exportButton)
              const edges=navigationEdges(a),navBox=node('div','移動: ')
              navBox.dataset.attemptDetail=''
              for(const e of navigationEnds(a)){
                const jump=node('button',`${e.kind}: ${e.ref}`)
                jump.dataset.navKind=e.kind;jump.dataset.navRef=e.ref
                jump.onclick=()=>{
                  const detail={from:{kind:e.kind,ref:e.ref},
                    forward:edges.filter(x=>x.source.ref===e.ref),
                    back:edges.filter(x=>x.target.ref===e.ref)}
                  dialog.dispatchEvent(new CustomEvent('sael:navigate',{bubbles:true,detail}))
                  navBox.querySelectorAll('[data-nav-target]').forEach(el=>el.remove())
                  for(const t of navigationTargets(detail,isKnownRef??undefined)){
                    const target=node('span',`→ ${t.kind}: ${t.ref}`);target.dataset.navTarget=''
                    navBox.append(target)
                  }
                }
                navBox.append(jump)
              }
              if(isKnownRef){
                const {unresolved}=resolveNavigation(a,isKnownRef)
                if(unresolved.length)navBox.append(node('p','リンク切れ: '+unresolved.join(', ')))
              }
              $('detail').append(navBox)
          },evidence)
        };$('rows').append(b)
      }
      if(rows.length>100){
        const prev=node('button','前の対象100件'),next=node('button','次の対象100件')
        prev.disabled=start===0;next.disabled=start+100>=rows.length
        prev.onclick=()=>showRows(Math.max(0,start-100))
        next.onclick=()=>showRows(start+100)
        $('rows').append(prev,node('span',(start+1)+'–'+Math.min(start+100,rows.length)+' / '+rows.length),next)
      }
      }
      showRows(0)
  }
  async function loadRegistered(){
    const id=++generation,asked=currentSnapshot()
    active?.abort();const controller=active=new AbortController()
    registered=[];$('batches').replaceChildren();clearBatch()
    $('status').textContent='登録済み実行を取得中…'
    try{
      const query=new URLSearchParams({snapshot:asked,profile:snapshot.profileId})
      const response=await request('/api/v1/regression-management?'+query,{signal:controller.signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      if(!response.ok)throw Error('登録済み実行を取得できません。')
      const envelope=await response.json(),data=envelope.data??envelope
      if(id!==generation||asked!==currentSnapshot())return
      if(data.snapshotId!==asked||data.profileId!==snapshot.profileId)throw Error('snapshot / profile が一致しません。')
      if(data.status!=='ok'||!Array.isArray(data.batches)||!data.batches.length){$('status').textContent='登録済み実行は未確認です。';return}
      registered=data.batches
      registeredSnapshot=asked
      registered.forEach((batch,i)=>{const option=node('option',String(batch.id??i));option.value=String(i);$('batches').append(option)})
      renderBatch({snapshotId:asked,profileId:snapshot.profileId,...registered[0]},asked,true)
    }catch(error){if(id===generation&&error.name!=='AbortError')$('status').textContent=error.message}
  }
  $('reload').onclick=loadRegistered
  $('batches').onchange=()=>{
    generation++;active?.abort();$('file').value=''
    try{
      const batch=registered[Number($('batches').value)]
      if(batch)renderBatch({snapshotId:registeredSnapshot,profileId:snapshot.profileId,...batch},currentSnapshot(),true)
    }
    catch(error){$('status').textContent=error.message}
  }
  button.onclick=()=>{
    dialog.showModal()
    if(returnTo&&returnTo.asked===currentSnapshot()&&returnTo.profileId===snapshot.profileId&&returnTo.jump.isConnected){
      $('detail').scrollTop=returnTo.top
      returnTo.jump.focus({preventScroll:true})
      returnTo=null
    }else loadRegistered()
  }
  $('file').onchange=async()=>{
    const file=$('file').files[0]
    if(!file)return
    const id=++generation,asked=currentSnapshot()
    active?.abort()
    clearBatch()
    $('batches').selectedIndex=-1
    try{
      if(file.size>16*1024*1024)throw Error('ファイルが大きすぎます。')
      const batch=JSON.parse(await file.text())
      if(id!==generation||asked!==currentSnapshot())return
      renderBatch(batch,asked)
    }catch(error){if(id===generation)$('status').textContent=error.message}
  }
  return {open:()=>dialog.showModal()}
}
