import {appendFrameBatches} from '../../services/frame-batch.js'
import {checkpointState, implementationState} from './matrix-evidence.mjs'

function add(parent, tag, text, cls) {
  const el = document.createElement(tag)
  if (text !== undefined) el.textContent = text
  if (cls) el.className = cls
  parent.append(el)
  return el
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
  compareButton.onclick=()=>compare(req,row)
  add(disclosure, 'p', ac.id + '　' + ac.expected)
  if (ob) add(disclosure, 'p', ob.condition + '　' + ob.reason)
  for (const line of details) add(disclosure, 'div', line)
  const applicability = applicable ? '適用' : ob?.naApproved ? '対象外・承認済み' :
    ob?.applicability === 'NA' ? '対象外の申請' : '未決'
  add(tr, 'td', applicability)
  add(tr, 'td', count('rtl') || '—')
  const implementation = add(tr, 'td', implementationState(row.implementation || []))
  if (row.implementation?.length) implementation.title = row.implementation.map(link =>
    link.traceId + ' → ' + link.artifactId + ' · ' + link.state + ' · ' + link.reviewState).join('\n')
  add(tr, 'td', new Set(cps.map(c => c.pattern.id)).size + ' / ' + cps.length)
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
    add(detail, 'summary', row.executionEvidence.map(item => item.checkpointId + ' ' + checkpointState(item.runs)).join(' · '))
    const freshness = {current:'現行', stale:'旧版', demo:'DEMO', blocked:'無効', other_profile:'別Profile'}
    for (const item of row.executionEvidence) {
      add(detail, 'div', item.patternId + ' / ' + item.checkpointId + ' · ' + checkpointState(item.runs))
      for (const run of item.runs) add(detail, 'div', run.runId + ' · ' +
        (freshness[run.freshness] || run.freshness) +
        (run.provenance === 'synthetic' ? ' · DEMO' : '') +
        ' · ' + (run.profileId || 'Profile未記録') + ' · ' + run.status.toUpperCase())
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
  dialog.id = 'matrix'
  dialog.setAttribute('aria-label', '検証マトリクス')
  let initialized = false
  button.onclick = () => {
    if (!initialized) {
      build(dialog, worker, profile, snapshotId, (req, row) => {
        dialog.close()
        choose(req, row)
      }, coverageArtifacts)
      initialized = true
    }
    dialog.showModal()
  }
}

export function coverageLines({counts, rates, gaps, dimensions}) {
  const lines = [`適用 ${counts.applicable} · 対象外（承認済み） ${counts.na} · 未決 ${counts.undecided}`]
  for (const [key, label] of [
    ['applicability', '適用判断'], ['plan', '計画充足'], ['implementation', '実装リンク充足'],
    ['evaluated', '実行・評価完了'], ['passed', '現行合格'],
  ]) {
    const {numerator, denominator, percent} = rates[key]
    lines.push(`${label} ${numerator}/${denominator} (${percent === null ? '分母なし' : percent + '%'})`)
  }
  if (dimensions) {
    for (const [key, label] of [
      ['obligations', '義務合格'], ['patterns', 'パターン関連承認'], ['checkers', 'チェッカー観測承認'],
      ['checkpointEvidence', 'チェックポイント評価'], ['checkpointPass', 'チェックポイント合格'],
    ]) {
      const rate = dimensions[key]
      if (!rate) continue
      const {numerator, denominator, percent} = rate
      lines.push(`${label} ${numerator}/${denominator} (${percent === null ? '分母なし' : percent + '%'})`)
    }
    const states = dimensions.evidenceStates
    if (states) lines.push(`評価 FAIL ${states.failed} · 評価競合 ${states.ambiguous} · 証跡不足・未実施 ${states.insufficient_or_unexecuted}`)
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
  const subtitle=add(top,'small',profile+'　/　集計中…')
  add(top, 'button', '閉じる　Esc').onclick = () => dialog.close()
  const coverage = add(dialog, 'div', undefined, 'mx-metrics mx-coverage')
  coverage.setAttribute('role', 'status')
  const metrics = add(dialog, 'div', undefined, 'mx-metrics')
  function displayMetrics({requirements,n,a,missing,linked,rtl}){
    subtitle.textContent=profile+'　/　末端要求 '+requirements+' 件'
    add(metrics,'span','登録義務 '+n)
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
  const count = add(tools, 'small')
  count.setAttribute('aria-live', 'polite')
  const retry=add(tools,'button','再試行')
  retry.hidden=true
  const prev = add(tools, 'button', '前へ'), next = add(tools, 'button', '次へ')
  const scroll = add(dialog, 'div', undefined, 'mx-scroll')
  const table = add(scroll, 'table')
  const head = add(add(table, 'thead'), 'tr')
  for (const name of ['要求 ↗','義務・観点 ▾','適用','RTLリンク','実装関連確認','パターン / 期待','SVAリンク','UVMリンク','Coverageリンク','Coverage実測（要求）','図・波形','実行結果','要確認'])
    add(head, 'th', name)
  const body = add(table, 'tbody')
  let start=0, ticket=0, searchTimer=0, requestStarted=0, requestKind='initial', measure=false
  const size=100
  function render(offset,kind='page',inputStarted){
    clearTimeout(searchTimer)
    measure=document.documentElement.hasAttribute('data-render-metrics')
    requestStarted=measure?(inputStarted??performance.now()):0
    requestKind=kind
    retry.hidden=true
    prev.disabled=next.disabled=true
    worker.postMessage({ticket:++ticket,start:offset,size,
      term:input.value.trim().toLowerCase(),flag:filter.selectedIndex?filter.value:'',flags:selectedFlags(),match:match.value})
  }
  worker.addEventListener('message',async ({data})=>{
    if(data?.type==='search')return
    if(data.ticket!==ticket)return
    if(data.error){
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
      for(const row of rows)rowElement(fragment,row,compare)
      body.append(fragment)
    },()=>ticket===current)
    if(!finished||ticket!==current)return
    body.setAttribute('aria-busy','false')
    count.textContent=data.total?(start+1)+'–'+Math.min(start+size,data.total)+' / '+data.total+' 行':'該当なし'
    prev.disabled=start===0
    next.disabled=start+size>=data.total
    if(timed)requestAnimationFrame(()=>requestAnimationFrame(()=>{
      if(ticket===current&&dialog.open&&document.documentElement.hasAttribute('data-render-metrics'))phase('paint')
    }))
  })
  input.oninput=()=>{
    clearTimeout(searchTimer)
    ++ticket
    worker.postMessage({type:'matrix-cancel'})
    prev.disabled=next.disabled=true
    count.textContent='検索中…'
    const inputStarted=performance.now()
    searchTimer=setTimeout(()=>render(0,'filter',inputStarted),150)
  }
  filter.onchange=()=>render(0,'filter')
  match.onchange=()=>render(0,'filter')
  for(const check of checks)check.onchange=()=>render(0,'filter')
  clearFlags.onclick=()=>{for(const check of checks)check.checked=false;filter.selectedIndex=0;render(0,'filter')}
  retry.onclick=()=>render(0)
  prev.onclick=()=>render(start-size)
  next.onclick=()=>render(start+size)
  render(0,'initial')
  loadCoverage(coverage, profile, snapshotId, coverageArtifacts, compare)
}
