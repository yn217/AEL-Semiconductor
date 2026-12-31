import {appendFrameBatches} from '../../services/frame-batch.js'
import {checkpointState, implementationState} from './matrix-evidence.mjs'

function add(parent, tag, text, cls) {
  const el = document.createElement(tag)
  if (text !== undefined) el.textContent = text
  if (cls) el.className = cls
  parent.append(el)
  return el
}

// Keep long histories out of the initial table. Each disclosure materializes
// only the next bounded slice and retains the user's position on return.
function appendDetails(host,items,render,limit=20) {
  let shown=0
  const more=add(host,'button','')
  function advance(){
    const f=document.createDocumentFragment(),end=Math.min(items.length,shown+limit)
    for(;shown<end;shown++)render(f,items[shown])
    more.before(f)
    more.hidden=shown===items.length
    more.textContent='続きを表示 · '+shown+' / '+items.length
  }
  more.onclick=advance
  advance()
}

function rowElement(body, row, compare) {
  const {req, ac, ob, applicable, counts, cps, observations, details, flags} = row
  const count = kind => counts instanceof Map ? counts.get(kind) : counts?.[kind]
  const flagList = flags instanceof Set ? [...flags] : Array.from(flags || [])
  const tr = add(body, 'tr')
  const first = add(tr, 'td')
  const open = add(first, 'button', req.id + ' ↗')
  open.onclick = () => compare(req)
  add(first, 'div', req.title)
  const obligation = add(tr, 'td')
  const disclosure = add(obligation, 'details')
  add(disclosure, 'summary', ob ? ob.id + ' · ' + ob.viewpoint : ac.id + ' · 未登録')
  const compareButton=add(obligation,'button',cps.length?'仕様とパタンを比較':'仕様と不足を確認')
  compareButton.className='mx-compare'
  compareButton.onclick=()=>compare(req,row)
  add(disclosure, 'p', ac.id + '　' + ac.expected)
  if (ob) add(disclosure, 'p', ob.condition + '　' + ob.reason)
  if(details.length>12){
    disclosure.addEventListener('toggle',function load(){
      if(!disclosure.open)return
      disclosure.removeEventListener('toggle',load)
      appendDetails(disclosure,details,(parent,line)=>add(parent,'div',line))
    })
  }else for(const line of details)add(disclosure,'div',line)
  const applicability = applicable ? '適用' : ob?.naApproved ? '対象外・承認済み' :
    ob?.applicability === 'NA' ? '対象外の申請' : '未決'
  add(tr, 'td', applicability)
  add(tr, 'td', count('rtl') || '—')
  const implementation = add(tr, 'td', implementationState(row.implementation || []))
  if (row.implementation?.length) {
    const info=add(implementation,'details')
    add(info,'summary','根拠 '+row.implementation.length+' 件')
    info.ontoggle=()=>{
      if(!info.open)return
      info.ontoggle=null
      appendDetails(info,row.implementation,(parent,link)=>add(parent,'div',
        link.traceId+' → '+link.artifactId+' · '+link.state+' · '+link.reviewState))
    }
  }
  const patterns=add(tr, 'td', new Set(cps.map(c => c.pattern.id)).size + ' / ' + cps.length)
  if(cps.length){
    const picker=add(patterns,'details')
    add(picker,'summary','照合先を選択')
    picker.ontoggle=()=>{
      if(!picker.open)return
      picker.ontoggle=null
      appendDetails(picker,cps,(parent,item)=>{
        const jump=add(parent,'button',item.pattern.id+' · '+item.cp.id)
        jump.onclick=()=>compare(req,row,item)
        add(parent,'div',item.cp.expected||'期待値未記録')
      })
    }
  }
  for (const kind of ['sva','uvm','coverage']) add(tr, 'td', count(kind) || '—')
  const measurement=add(tr,'td'), measured=row.measuredCoverage
  if(!measured?.count)measurement.textContent='現行実測なし'
  else{
    const detail=add(measurement,'details')
    add(detail,'summary',measured.count+' 件（要求単位）')
    for(const m of measured.items){
      const percent=m.total?Math.round(10000*m.covered/m.total)/100:null
      add(detail,'div',m.runId+' · '+m.artifactId+' · '+m.metric+' '+m.covered+'/'+m.total+
        (percent===null?' (N/A)':' ('+percent+'%)'))
    }
    if(measured.count>measured.items.length)add(detail,'div','ほか '+(measured.count-measured.items.length)+' 件')
  }
  add(tr, 'td', (count('diagram') || 0) + (count('timing') || 0) || '—')
  const execution = add(tr, 'td')
  if (ob?.naApproved) execution.textContent = '対象外'
  else if (!row.executionEvidence?.length) execution.textContent = '期待なし'
  else {
    const detail = add(execution, 'details')
    const evidence=row.executionEvidence
    add(detail, 'summary', evidence.slice(0,4).map(item => item.checkpointId + ' ' + checkpointState(item.runs)).join(' · ')+
      (evidence.length>4?' · ほか '+(evidence.length-4)+' 件':''))
    const freshness = {current:'現行', stale:'旧版', demo:'DEMO', blocked:'無効', other_profile:'別Profile'}
    const runLine=(parent,run)=>add(parent,'div',run.runId + ' · ' +
        (freshness[run.freshness] || run.freshness) +
        (run.provenance === 'synthetic' ? ' · DEMO' : '') +
        ' · ' + (run.profileId || 'Profile未記録') + ' · ' + run.status.toUpperCase() +
        (['pass','fail'].includes(run.status)&&!run.artifactValid?' · 証跡欠損':''))
    const renderEvidence=(parent,item)=>{
      const section=add(parent,'div')
      add(section,'strong',item.patternId+' / '+item.checkpointId+' · '+checkpointState(item.runs))
      if(item.runs.length>12)appendDetails(section,item.runs,runLine)
      else for(const run of item.runs)runLine(section,run)
    }
    if(evidence.length>4||evidence.some(item=>item.runs.length>12)){
      detail.ontoggle=()=>{
        if(!detail.open)return
        detail.ontoggle=null;appendDetails(detail,evidence,renderEvidence,6)
      }
    }else{
      for(const item of evidence)renderEvidence(detail,item)
    }
  }
  const gaps = flagList.filter(flag => flag !== '未実施' && flag !== '対象外・承認済み')
  add(tr, 'td', gaps.join('・') || (ob?.naApproved ? '—' : '承認未確認'), 'mx-gaps')
}

export function setupMatrix(worker, choose, profile = 'default', snapshotId, trigger=null, coverageArtifacts=[]) {
  const css = add(document.head, 'link')
  css.rel = 'stylesheet'
  css.href = '/styles/matrix.css'
  const button = trigger || add(document.getElementById('evidence-commands'), 'button', '検証表')
  button.id = 'matrix-open'
  button.setAttribute('aria-haspopup', 'dialog')
  const dialog = add(document.body, 'dialog')
  const back=add(document.body,'button','検証表の選択行に戻る','mx-return')
  back.hidden=true
  let returnPoint=null
  function resume(){
    const point=returnPoint
    back.hidden=true
    if(!dialog.open)dialog.showModal()
    if(!point)return
    point.scroll.scrollLeft=point.left;point.scroll.scrollTop=point.top
    if(point.focus?.isConnected)point.focus.focus({preventScroll:true})
    returnPoint=null
  }
  back.onclick=resume
  dialog.id = 'matrix'
  dialog.setAttribute('aria-label', '検証マトリクス')
  let initialized = false
  button.onclick = () => {
    if (!initialized) {
      build(dialog, worker, profile, snapshotId, async (req, row, checkpoint) => {
        const scroll=dialog.querySelector('.mx-scroll'),focus=document.activeElement
        const mark=focus.closest?.('tbody tr')
        dialog.querySelector('tr.mx-selected')?.classList.remove('mx-selected')
        mark?.classList.add('mx-selected')
        const point=returnPoint={scroll,focus,top:scroll.scrollTop,left:scroll.scrollLeft}
        back.title=req.id+' · '+(checkpoint?.cp.id||row?.ob?.id||row?.ac?.id||'')
        dialog.close()
        back.hidden=false
        if(await choose(req, row, checkpoint)===false&&returnPoint===point)resume()
      }, coverageArtifacts)
      initialized = true
    }
    resume()
  }
}

export function coverageLines({counts, rates, gaps, dimensions, executionStates}) {
  const lines = [`適用 ${counts.applicable} · 対象外（承認済み） ${counts.na} · 未決 ${counts.undecided}`]
  for (const [key, label] of [
    ['applicability', '適用判断'], ['plan', '計画充足'], ['implementation', '実装リンク充足'],
    ['evaluated', '実行・評価記録'], ['passed', '現行記録 PASS'],
  ]) {
    const {numerator, denominator, percent} = rates[key]
    lines.push(`${label} ${numerator}/${denominator ?? '?'} (${percent === null ? (denominator === null ? '分母未確定' : '分母なし') : percent + '%'})`)
  }
  if (executionStates) lines.push('登録パタンの現行実行記録（承認・実装充足と独立） · ' +
    Object.entries(executionStates).map(([state,count])=>`${state} ${count}`).join(' · '))
  if (dimensions) {
    for (const [key, label] of [
      ['obligations', '義務合格'], ['patterns', 'パターン関連承認'], ['checkers', 'チェッカー観測承認'],
      ['checkpointEvidence', 'チェックポイント評価記録'], ['checkpointPass', 'チェックポイント記録 PASS'],
      ['runs', '実行記録の全結果 PASS'],
    ]) {
      const rate = dimensions[key]
      if (!rate) continue
      const {numerator, denominator, percent} = rate
      lines.push(`${label} ${numerator}/${denominator ?? '?'} (${percent === null ? (denominator === null ? '分母未確定' : '分母なし') : percent + '%'})`)
    }
    const runs = dimensions.runStates
    if (runs) lines.push(`実行記録 PASS ${runs.passed} · FAIL ${runs.failed} · 競合 ${runs.ambiguous} · 不完全 ${runs.incomplete}`)
    const states = dimensions.evidenceStates
    if (states) lines.push(`評価 FAIL ${states.failed} · 評価競合 ${states.ambiguous} · 証跡不足・未実施 ${states.insufficient_or_unexecuted}`)
    const audit = dimensions.checkpointAudit
    if (audit) lines.push(`記録 PASS の証跡監査 · 要確認 ${audit.suspect} · 比較件数未確認 ${audit.unverified} · 確認済み ${audit.qualified}`)
    if (dimensions.scope) {
      const scope = dimensions.scope === 'Registered patterns for scoped obligations; profile checkers; approved linked applicable checkpoints'
        ? '対象義務の登録パターン · プロファイルのチェッカー · 適用対象の承認済み関連チェックポイント'
        : dimensions.scope
      lines.push('集計範囲 · ' + scope)
    }
  }
  if (gaps) lines.push(`未リンク ${gaps.unlinked} · 証跡不足 ${gaps.insufficient_evidence} · 未実施 ${gaps.unexecuted} · FAIL ${gaps.failed}`)
  return lines
}

async function loadCoverage(container, profile, snapshotId, coverageArtifacts, compare) {
  container.replaceChildren()
  container.setAttribute('aria-busy', 'true')
  add(container, 'small', '承認・証跡の充足率を集計中…')
  try {
    const response = await fetch('/api/browse/' + snapshotId + '/matrix-coverage')
    if (!response.ok) throw Error('coverage')
    const data = await response.json()
    if (data.snapshotId !== snapshotId || data.profileId !== profile) throw Error('snapshot')
    container.replaceChildren()
    add(container, 'strong', 'プロファイル全体の承認・証跡の充足率')
    for (const line of coverageLines(data.summary)) add(container, 'span', line)
    add(container,'button','Coverage画面').onclick=async()=>(await import('../coverage/coverage-dashboard.mjs'))
      .openCoverageDashboard(snapshotId,{openRequirement:id=>compare({id})})
    const n=data.summary.functionalCoverage?.measurements||0
    const measured=add(container,'button',n?'実測 Coverage · '+n+' 件':'実測 Coverage · 未測定')
    measured.disabled=!n&&!coverageArtifacts.length
    measured.onclick=()=>openFunctionalCoverage(snapshotId,profile,coverageArtifacts)
  } catch {
    container.replaceChildren()
    add(container, 'small', '承認・証跡の充足率を取得できません。')
    add(container, 'button', '再試行').onclick = () => loadCoverage(container, profile, snapshotId, coverageArtifacts, compare)
  } finally {
    container.setAttribute('aria-busy', 'false')
  }
}

function openFunctionalCoverage(snapshotId,profile,coverageArtifacts=[]){
  const dialog=document.createElement('dialog')
  dialog.setAttribute('aria-label','実測機能カバレッジ')
  dialog.innerHTML=`<header><strong>実測機能カバレッジ</strong><button data-close>閉じる</button></header>
    <p>実行ごとの報告値です。複数 run は合算しません。</p><div data-items></div><div data-detail-host></div><div data-detail-view></div>
    <nav><button data-prev>前へ</button><button data-next>次へ</button></nav><p role="status"></p>`
  document.body.append(dialog)
  const find=s=>dialog.querySelector(s)
  function showArtifact(id){
    import('../coverage/functional-coverage.mjs').then(m=>m.renderFunctionalCoverage(
      find('[data-detail-view]'),{snapshotId,profileId:profile,artifactId:id,fetchJson:m.defaultFetch(snapshotId)}))
      .catch(error=>find('[role=status]').textContent=error.message)
  }
  const sources=find('[data-detail-host]')
  for(const id of coverageArtifacts)add(sources,'button','定義詳細 · '+id).onclick=()=>showArtifact(id)
  let start=0, controller=null
  async function load(offset){
    controller?.abort();controller=new AbortController()
    const current=controller
    find('[data-prev]').disabled=find('[data-next]').disabled=true
    find('[role=status]').textContent='取得中…'
    try{
      const response=await fetch('/api/browse/'+snapshotId+'/functional-coverage?start='+offset+'&size=100',
        {signal:current.signal})
      if(!response.ok)throw Error('取得できません')
      const data=await response.json()
      if(current.signal.aborted)return
      start=data.start
      const list=find('[data-items]')
      list.replaceChildren()
      for(const item of data.items){
        add(list,'p',item.requirementId+' · '+item.metric+' · '+item.covered+'/'+item.total+
          ' ('+(item.percent===null?'N/A':item.percent+'%')+') · '+item.runId+' · '+item.artifactId)
      }
      const detail=find('[data-detail-host]')
      detail.replaceChildren()
      for(const id of coverageArtifacts)add(detail,'button','定義詳細 · '+id).onclick=()=>showArtifact(id)
      for(const id of [...new Set(data.items.map(i=>i.artifactId))]){
        add(detail,'button','bin 詳細 · '+id).onclick=async()=>{
          showArtifact(id)
        }
      }
      find('[role=status]').textContent=(data.total?start+1:0)+'–'+Math.min(start+100,data.total)+' / '+data.total
      find('[data-prev]').disabled=start===0
      find('[data-next]').disabled=start+100>=data.total
    }catch(error){if(error.name!=='AbortError')find('[role=status]').textContent=error.message}
  }
  find('[data-close]').onclick=()=>dialog.close()
  find('[data-prev]').onclick=()=>load(Math.max(0,start-100))
  find('[data-next]').onclick=()=>load(start+100)
  dialog.onclose=()=>{controller?.abort();dialog.remove()}
  dialog.showModal();load(0)
}

function build(dialog, worker, profile, snapshotId, compare, coverageArtifacts) {
  const top = add(dialog, 'div', undefined, 'mx-bar')
  add(top, 'strong', '検証マトリクス')
  const scope=profile+(snapshotId?'　/　版 '+snapshotId.slice(0,10):'')
  const subtitle=add(top,'small',scope+'　/　集計中…')
  subtitle.title=snapshotId||profile
  add(top, 'button', '閉じる　Esc').onclick = () => dialog.close()
  const coverage = add(dialog, 'div', undefined, 'mx-metrics mx-coverage')
  coverage.setAttribute('role', 'status')
  const metrics = add(dialog, 'div', undefined, 'mx-metrics')
  function displayMetrics({requirements,n,a,na,undecided,missing,linked,rtl}){
    subtitle.textContent=scope+'　/　末端要求 '+requirements+' 件'
    add(metrics,'span','登録義務 '+n)
    add(metrics,'span','適用 '+a+' · 対象外（承認済み） '+na+' · 未決 '+undecided)
    add(metrics,'span','義務未登録の受入条件 '+missing)
    for (const [name, value] of [['パターン関連承認', linked], ['RTL 関連承認', rtl]]) {
      add(metrics, 'span', name + ' ' + value + '/' + a + (a ? ' (' + (100 * value / a).toFixed(1) + '%)' : ' (N/A)'))
    }
  }
  add(dialog, 'small', '適用判断は登録義務と未登録の受入条件が分母です。ほかの率は適用義務が分母です。未承認の関連付けは詳細で確認できます。')
  const tools = add(dialog, 'div', undefined, 'mx-bar')
  const input = add(tools, 'input')
  input.type = 'search'
  input.placeholder = '要求・義務・パターン・期待値を検索'
  input.setAttribute('aria-label', input.placeholder)
  add(tools, 'small', '検索・絞り込みは表の行にのみ適用します。')
  const filter = add(tools, 'select')
  filter.setAttribute('aria-label', '状態で絞り込み')
  const flagLabels=['適用未決','対象外の申請','対象外・承認済み','義務未登録','RTL 不足','RTL 候補のみ','パターン未リンク','パターン候補のみ',
    '期待未登録','観測未リンク','範囲未解決','未実施','証跡不足','FAIL 記録','DEMO']
  for (const label of ['すべて',...flagLabels]) {
    add(filter, 'option', label)
  }
  const multi=add(tools,'details'), multiTitle=add(multi,'summary','複数状態で絞る')
  const match=add(multi,'select');match.setAttribute('aria-label','状態の一致条件')
  for(const [value,label] of [['all','すべて一致'],['any','いずれか一致']]){
    const option=add(match,'option',label);option.value=value
  }
  const checks=flagLabels.map(label=>{
    const wrap=add(multi,'label'), input=add(wrap,'input');input.type='checkbox';input.value=label
    wrap.append(document.createTextNode(label));return input
  })
  const clearFlags=add(multi,'button','複数条件を解除')
  const selectedFlags=()=>checks.filter(input=>input.checked).map(input=>input.value).join('|')
  const presets=add(dialog,'div',undefined,'mx-queue')
  presets.setAttribute('aria-label','確認する残件')
  presets.setAttribute('role','group')
  add(presets,'strong','残件')
  const shortcuts=[
    ['RTL 対応',['RTL 不足','RTL 候補のみ','範囲未解決']],
    ['検証計画',['義務未登録','パターン未リンク','パターン候補のみ','期待未登録']],
    ['観測・証跡',['観測未リンク','証跡不足']],
    ['未実施',['未実施']],['失敗',['FAIL 記録']],['対象外',['対象外の申請','対象外・承認済み']]
  ].map(([label,flags])=>{
    const b=add(presets,'button',label)
    b.title=flags.join(' または ')
    b.onclick=()=>{
      const clear=b.getAttribute('aria-pressed')==='true'
      filter.selectedIndex=0;match.value='any'
      for(const c of checks)c.checked=!clear&&flags.includes(c.value)
      multi.open=false;render(0,'filter')
    }
    return {b,flags}
  })
  const earlier=add(presets,'button','前の行'),later=add(presets,'button','次の行')
  earlier.title='前の行に移動（↑）';later.title='次の行に移動（↓）'
  const axis=add(presets,'select');axis.setAttribute('aria-label','表示する列')
  for(const [key,name] of [['all','すべての列'],['links','RTL・実装'],['plan','計画・観測'],['runs','実行結果・実測']]){
    add(axis,'option',name).value=key
  }
  const order=add(presets,'select');order.setAttribute('aria-label','行の並び順')
  for(const [key,name] of [['source','原文順'],['requirement','要求ID順'],['gaps','要確認の種類が多い順']])
    add(order,'option',name).value=key
  order.title='要確認の種類の数で並べます。重大度の判定は含みません。'
  order.onchange=()=>render(0,'sort')
  const reset=add(presets,'button','条件をリセット')
  reset.onclick=()=>{
    input.value='';filter.selectedIndex=0;match.value='all';order.value='source'
    for(const c of checks)c.checked=false
    multi.open=false;render(0,'filter')
  }
  const count = add(tools, 'small')
  count.setAttribute('aria-live', 'polite')
  const retry=add(tools,'button','再試行')
  retry.hidden=true
  const prev = add(tools, 'button', '前へ'), next = add(tools, 'button', '次へ')
  const scroll = add(dialog, 'div', undefined, 'mx-scroll')
  const table = add(scroll, 'table')
  axis.onchange=()=>{table.dataset.axis=axis.value;scroll.scrollLeft=0}
  const head = add(add(table, 'thead'), 'tr')
  for (const name of ['要求 ↗','義務・観点 ▾','適用','RTLリンク','実装関連確認','パターン / 期待','SVAリンク','UVMリンク','Coverageリンク','Coverage実測（要求）','図・波形','実行結果','要確認'])
    add(head, 'th', name)
  const body = add(table, 'tbody')
  let start=0, requested=0, ticket=0, searchTimer=0, requestStarted=0, requestKind='initial', measure=false
  const size=100
  const storageKey='sael:matrix:v1:'+JSON.stringify([snapshotId,profile])
  let saved=null,restorePosition=null,saveTimer=0,revoked=false
  try{
    const value=JSON.parse(sessionStorage.getItem(storageKey)||'null')
    if(value&&typeof value==='object'){
      filter.selectedIndex=flagLabels.includes(value.flag)?flagLabels.indexOf(value.flag)+1:0
      match.value=['all','any'].includes(value.match)?value.match:'all'
      for(const check of checks)check.checked=Array.isArray(value.flags)&&value.flags.includes(check.value)
      order.value=['source','requirement','gaps'].includes(value.order)?value.order:'source'
      axis.value=['all','links','plan','runs'].includes(value.axis)?value.axis:'all'
      table.dataset.axis=axis.value
      if(Number.isSafeInteger(value.start)&&value.start>=0&&value.start%size===0)
        saved={start:value.start,top:Math.max(0,Number(value.top)||0),left:Math.max(0,Number(value.left)||0),
          row:typeof value.row==='string'?value.row:null}
    }
  }catch{}
  function savePosition(){
    if(revoked||body.inert||input.value.trim())return
    try{sessionStorage.setItem(storageKey,JSON.stringify({flag:filter.selectedIndex?filter.value:'',
      flags:checks.filter(c=>c.checked).map(c=>c.value),match:match.value,order:order.value,axis:axis.value,
      start,top:scroll.scrollTop,left:scroll.scrollLeft,row:body.querySelector('tr.mx-selected')?.dataset.matrixRow||null}))}catch{}
  }
  function queuePosition(){clearTimeout(saveTimer);saveTimer=setTimeout(savePosition,200)}
  scroll.addEventListener('scroll',queuePosition,{passive:true})
  dialog.addEventListener('close',()=>{clearTimeout(saveTimer);savePosition()})
  window.addEventListener('pagehide',()=>{clearTimeout(saveTimer);savePosition()})
  axis.addEventListener('change',queuePosition)
  window.addEventListener('sael:permission-revoked',()=>{
    revoked=true;clearTimeout(saveTimer)
    try{sessionStorage.removeItem(storageKey)}catch{}
  },{once:true})
  let rowTotal=0,focusAfterPage=null
  function updateSteps(){
    const selected=body.querySelector('tr.mx-selected')
    earlier.disabled=body.inert||!rowTotal||(!start&&(!selected||!selected.previousElementSibling))
    later.disabled=body.inert||!rowTotal||!!(selected&&!selected.nextElementSibling&&start+body.rows.length>=rowTotal)
  }
  function markRow(row){
    if(!row||row.classList.contains('mx-selected'))return
    body.querySelector('tr.mx-selected')?.classList.remove('mx-selected')
    row.classList.add('mx-selected')
    updateSteps()
    queuePosition()
  }
  function focusRow(row){
    if(!row||!dialog.open)return
    markRow(row)
    const button=row.querySelector('.mx-compare')
    button.focus({preventScroll:true})
    button.scrollIntoView({block:'nearest',inline:'nearest'})
  }
  function step(delta){
    if(body.inert||(delta<0?earlier:later).disabled)return
    const selected=body.querySelector('tr.mx-selected')
    const nextRow=delta<0?selected?.previousElementSibling:selected?selected.nextElementSibling:body.firstElementChild
    if(nextRow)focusRow(nextRow)
    else render(start+delta*size,'page',undefined,delta<0?'last':'first')
  }
  earlier.onclick=()=>step(-1)
  later.onclick=()=>step(1)
  body.addEventListener('focusin',e=>markRow(e.target.closest('tr')))
  body.addEventListener('keydown',e=>{
    if(e.altKey||e.ctrlKey||e.metaKey||e.shiftKey||!['ArrowUp','ArrowDown'].includes(e.key))return
    e.preventDefault();e.stopPropagation()
    step(e.key==='ArrowDown'?1:-1)
  })
  function render(offset,kind='page',inputStarted,landing=null){
    clearTimeout(searchTimer)
    focusAfterPage=landing
    requested=offset
    const flags=selectedFlags()
    const selected=flags?flags.split('|'):[]
    for(const item of shortcuts){
      const active=!filter.selectedIndex&&selected.length===item.flags.length&&
        (selected.length===1||match.value==='any')&&item.flags.every(f=>selected.includes(f))
      item.b.setAttribute('aria-pressed',String(active))
    }
    multiTitle.textContent=selected.length?'複数状態 · '+selected.length+' 件（'+(match.value==='any'?'いずれか':'すべて')+'）':'複数状態で絞る'
    body.inert=true;body.setAttribute('aria-busy','true')
    earlier.disabled=later.disabled=true
    count.textContent='検索中…'
    measure=document.documentElement.hasAttribute('data-render-metrics')
    requestStarted=measure?(inputStarted??performance.now()):0
    requestKind=kind
    retry.hidden=true
    prev.disabled=next.disabled=true
    worker.postMessage({ticket:++ticket,start:offset,size,
      term:input.value.trim().toLowerCase(),flag:filter.selectedIndex?filter.value:'',flags,match:match.value,order:order.value})
  }
  worker.addEventListener('message',async ({data})=>{
    // The shared graph worker also serves navigation and file searches.
    // Their tickets are independent and can coincide with a matrix request.
    if(!data||data.type!=null||data.ticket!==ticket)return
    if(data.error){
      body.replaceChildren();body.inert=false;body.setAttribute('aria-busy','false')
      count.textContent=data.busy?'検索が混み合っています。':'集計できません。最新版を読み込んでください。'
      retry.hidden=!data.busy
      return
    }
    if(!metrics.childElementCount)displayMetrics(data.summary)
    const timed=measure, started=requestStarted, kind=requestKind
    const phase=name=>window.dispatchEvent(new CustomEvent('sael:render-phase',{
      detail:{phase:'matrix-'+kind+'-'+name,ms:performance.now()-started}}))
    if(timed)phase('response')
    start=data.start
    const current=ticket
    body.replaceChildren()
    body.setAttribute('aria-busy','true')
    scroll.scrollTop=0
    const finished=await appendFrameBatches(data.items, rows=>{
      const fragment=document.createDocumentFragment()
      for(const row of rows){
        rowElement(fragment,row,compare)
        fragment.lastElementChild.dataset.matrixRow=JSON.stringify([row.req.id,row.ac.id,row.ob?.id||null])
      }
      body.append(fragment)
    },()=>ticket===current)
    if(!finished||ticket!==current)return
    body.inert=false;body.setAttribute('aria-busy','false')
    rowTotal=data.total
    if(restorePosition){
      const position=restorePosition;restorePosition=null
      const row=[...body.rows].find(r=>r.dataset.matrixRow===position.row)
      if(row)markRow(row)
      scroll.scrollTop=position.top;scroll.scrollLeft=position.left
    }
    if(focusAfterPage)focusRow(focusAfterPage==='first'?body.firstElementChild:body.lastElementChild)
    updateSteps()
    count.textContent=data.total?(start+1)+'–'+Math.min(start+size,data.total)+' / '+data.total+' 行':'該当なし'
    prev.disabled=start===0
    next.disabled=start+size>=data.total
    queuePosition()
    if(timed)requestAnimationFrame(()=>requestAnimationFrame(()=>{
      if(ticket===current&&dialog.open&&document.documentElement.hasAttribute('data-render-metrics'))phase('paint')
    }))
  })
  input.oninput=()=>{
    body.inert=true;body.setAttribute('aria-busy','true')
    clearTimeout(searchTimer)
    ++ticket
    worker.postMessage({type:'matrix-cancel'})
    earlier.disabled=later.disabled=true
    prev.disabled=next.disabled=true
    count.textContent='検索中…'
    const inputStarted=performance.now()
    searchTimer=setTimeout(()=>render(0,'filter',inputStarted),150)
  }
  filter.onchange=()=>render(0,'filter')
  match.onchange=()=>render(0,'filter')
  for(const check of checks)check.onchange=()=>render(0,'filter')
  clearFlags.onclick=()=>{for(const check of checks)check.checked=false;filter.selectedIndex=0;render(0,'filter')}
  retry.onclick=()=>render(requested)
  prev.onclick=()=>render(start-size)
  next.onclick=()=>render(start+size)
  restorePosition=saved
  render(saved?.start||0,'initial')
  loadCoverage(coverage, profile, snapshotId, coverageArtifacts, compare)
}
