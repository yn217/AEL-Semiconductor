// Coverage dashboard fetch coordination: stale responses are dropped and
// details are accepted only when their scopeDigest matches the aggregate.
export function scopeKey(filters) {
  return JSON.stringify([filters.profileId ?? null, filters.runId ?? null, filters.requirementIds ? [...filters.requirementIds].sort() : null]);
}

export function createCoverageController(fetchAggregate, fetchMembers) {
  let seq = 0;
  const state = { filters: null, aggregate: null, members: null, error: null, status: "idle" };

  async function setFilters(filters) {
    const ticket = ++seq;
    state.filters = filters;
    state.aggregate = state.members = state.error = null;
    state.status = "loading";
    try {
      const aggregate = await fetchAggregate(filters);
      if (ticket !== seq) return false;
      state.aggregate = aggregate;
      state.status = "ready";
      return true;
    } catch (error) {
      if (ticket !== seq) return false;
      state.error = error;
      state.status = "error";
      return false;
    }
  }

  async function openMetric(metric) {
    const ticket = ++seq;
    const aggregate = state.aggregate;
    if (!aggregate) return false;
    try {
      const detail = await fetchMembers(state.filters, metric);
      if (ticket !== seq) return false;
      if (detail.scopeDigest !== aggregate.scopeDigest) {
        state.members = null;
        state.status = "stale";
        return false;
      }
      state.members = detail;
      state.status = "ready";
      return true;
    } catch (error) {
      if (ticket !== seq) return false;
      state.error = error;
      state.status = "error";
      return false;
    }
  }

  // Unknown counts are reported as-is; a missing count stays null, never 0.
  function cell(slice) {
    if (!slice) return { text: "—", reason: "not-measured" };
    if (slice.denominator == null) return { text: "—", reason: "denominator-unknown" };
    if (slice.denominator === 0) return { text: "—", reason: "not-applicable" };
    if (slice.numerator == null) return { text: `—/${slice.denominator}`, reason: "numerator-unknown" };
    return { text: `${slice.numerator}/${slice.denominator}`, reason: null };
  }

  return { state, setFilters, openMetric, cell };
}

const COLUMNS = [
  ['obligations', '義務数'], ['plan', '計画充足'], ['implementation', '実装リンク'],
  ['evaluated', '実行'], ['passed', 'PASS'], ['undecided', '未決'], ['excluded', '除外'],
]
const STATE = {complete: '充足', incomplete: '未達', unknown: '不明', not_applicable: '対象なし', count: ''}

function add(parent, tag, text, cls) {
  const el = document.createElement(tag)
  if (text !== undefined) el.textContent = text
  if (cls) el.className = cls
  parent.append(el)
  return el
}

export function cellText(cell) {
  if (cell.state === 'count') return {text: String(cell.count), title: ''}
  if (cell.state === 'unknown') return {text: '—', title: cell.reason || '分母不明'}
  if (cell.state === 'not_applicable') return {text: '0/0 対象なし', title: cell.reason || '率なし'}
  return {text: `${cell.numerator}/${cell.denominator} ${STATE[cell.state]}`, title: `${cell.percent}%`}
}

function tableRow(body, label, cells, onMetric, scope = null) {
  const tr = add(body, 'tr')
  add(tr, 'th', label).scope = 'row'
  for (const [key] of COLUMNS) {
    const {text, title} = cellText(cells[key])
    const td = add(tr, 'td', text)
    if(onMetric&&['plan','implementation','evaluated','passed'].includes(key)){
      td.textContent=''
      const button=add(td,'button',text);button.type='button';button.onclick=()=>onMetric(key,scope)
    }
    td.dataset.cell = key
    td.dataset.state = cells[key].state
    if (title) td.title = title
    if (cells[key].state === 'unknown') add(td, 'small', cells[key].reason, 'cov-reason')
  }
}

export function renderPlanTable(container, data, onMetric) {
  const table = add(container, 'table')
  const head = add(add(table, 'thead'), 'tr')
  add(head, 'th', '要求 (IP: ' + (data.ip.id || '未判定') + ')')
  for (const [, label] of COLUMNS) add(head, 'th', label)
  const body = add(table, 'tbody')
  tableRow(body, 'IP全体 (' + data.profileId + ')', data.total, onMetric)
  for (const row of data.rows) tableRow(body, row.id || '義務なし', row, onMetric,
    row.id&&row.scopeDigest?{requirementId:row.id,scopeDigest:row.scopeDigest}:null)
  return table
}

export function renderDashboard(container, data, {onRun,onMetric,openRequirement} = {}) {
  container.replaceChildren()
  const bar = add(container, 'div', undefined, 'cov-bar')
  for (const [label, value] of [['scope', data.scopeDigest.slice(0, 12)], ['IP', data.ip.id || '未判定'],
    ['profile', data.profileId], ['snapshot', data.snapshotId.slice(0, 12)]]) {
    add(bar, 'span', `${label}: ${value}`)
  }
  const select = add(bar, 'select')
  select.setAttribute('aria-label', 'run filter')
  add(select, 'option', 'run: すべて').value = ''
  for (const run of data.runs) add(select, 'option', run).value = run
  select.value = data.runId || ''
  select.onchange = () => onRun?.(select.value)
  add(bar, 'span', '鮮度: ' + (data.freshness.state === 'current' ? '現行版' : '古い') , 'cov-freshness')
  add(container, 'p', '集計条件: ' + data.aggregation, 'cov-aggregation')
  const tabs = add(container, 'div', undefined, 'cov-tabs')
  tabs.setAttribute('role', 'tablist')
  const panel = add(container, 'div', undefined, 'cov-panel')
  panel.setAttribute('role', 'tabpanel')
  const views = {
    plan: () => renderPlanTable(panel, data,onMetric),
    execution: () => {
      add(panel,'p','適用義務に登録されたパタン候補の現行実行結果です。実装リンクの承認や機能coverageとは独立しています。')
      const table=add(panel,'table'),head=add(table,'tr')
      add(head,'th','実行状態');add(head,'th','義務数')
      for(const [state,count] of Object.entries(data.executionStates||{})){
        const row=add(table,'tr');add(row,'td',state);add(row,'td',String(count))
      }
    },
    measured: () => {
      if(data.measured.state!=='measured'){add(panel,'p','未測定。0 hitではありません。');return}
      const table=add(panel,'table'), head=add(table,'tr')
      for(const label of ['metric','run','要求','測定値','artifact'])add(head,'th',label)
      for(const m of data.measured.items||[]){
        const row=add(table,'tr');add(row,'td',m.metric);add(row,'td',m.runId)
        const req=add(row,'td');const button=add(req,'button',m.requirementId)
        button.onclick=()=>openRequirement?.(m.requirementId)
        add(row,'td',m.percent==null?'—':`${m.covered}/${m.total} (${m.percent}%)`)
        add(row,'td',m.artifactId)
      }
      add(panel,'p','instance/bin の詳細は登録された測定情報に含まれません。'+(data.measured.truncated?'先頭100件を表示。':''))
    },
  }
  const buttons = {}
  function show(name) {
    panel.replaceChildren()
    for (const [key, button] of Object.entries(buttons)) button.setAttribute('aria-selected', String(key === name))
    views[name]()
  }
  for (const [name, label] of [['plan', '計画・実装'], ['execution','実行状態'], ['measured', '測定coverage']]) {
    const button = add(tabs, 'button', label)
    button.setAttribute('role', 'tab')
    button.onclick = () => show(name)
    buttons[name] = button
  }
  show('plan')
}

export async function openCoverageDashboard(snapshotId,{openRequirement}={}) {
  const dialog = document.createElement('dialog')
  dialog.id = 'coverage-dashboard'
  dialog.setAttribute('aria-label', 'Coverage')
  const header = add(dialog, 'header')
  add(header, 'strong', 'Coverage')
  add(header, 'button', '閉じる').onclick = () => dialog.close()
  const status = add(dialog, 'p')
  status.setAttribute('role', 'status')
  const content = add(dialog, 'div')
  document.body.append(dialog)
  let ticket = 0
  let aggregate=null
  let loading=false
  async function drill(metric,scope=null){
    if(loading)return
    const mine=++ticket, data=aggregate
    if(!data)return
    status.textContent='詳細を取得中…'
    const digest=scope?.scopeDigest||data.scopeDigest
    const query=new URLSearchParams({metric,digest,...(data.runId?{run:data.runId}:{}),
      ...(scope?.requirementId?{requirement:scope.requirementId}:{})})
    const fetchDetail=async (kind,offset=null)=>{
      const params=new URLSearchParams(query)
      if(offset!==null)params.set('offset',String(offset))
      const response=await fetch(`/api/browse/${snapshotId}/coverage-dashboard/${kind}?${params}`)
      if(!response.ok)throw Error('詳細を取得できません。集計を更新してください。')
      const result=await response.json()
      if(result.snapshotId!==snapshotId||result.data.scopeDigest!==digest)throw Error('集計範囲が一致しません。')
      return result.data
    }
    try{
      const detail=await fetchDetail('members',0);if(mine!==ticket)return
      content.replaceChildren()
      add(content,'button','集計に戻る').onclick=()=>{ticket++;renderDashboard(content,data,options);status.textContent=''}
      add(content,'strong',metric+' · '+JSON.stringify(detail.denominatorBreakdown))
      const filter=add(content,'select')
      filter.setAttribute('aria-label','検証義務の状態')
      for(const [key,label] of Object.entries({all:'全件',missing:'未達',unknown:'適用未決',excluded:'分母外',met:'充足'}))
        filter.add(new Option(label,key))
      const download=add(content,'button','同じ範囲をCSV出力')
      download.onclick=async()=>{
        const selected=filter.value
        try{
          const result=await fetchDetail('export');if(mine!==ticket||selected!==filter.value)return
          const url=URL.createObjectURL(new Blob([result.csv],{type:'text/csv;charset=utf-8'}))
          const a=document.createElement('a');a.href=url;a.download='coverage-'+metric+'.csv';a.click();URL.revokeObjectURL(url)
        }catch(error){if(mine===ticket)status.textContent=error.message}
      }
      const pages=add(content,'section')
      let pageTicket=0
      async function page(offset,first=null){
        const request=++pageTicket
        download.disabled=true
        pages.replaceChildren()
        status.textContent='検証義務を取得中…'
        let current=first
        try{if(!current)current=await fetchDetail('members',offset)}
        catch(error){if(mine===ticket&&request===pageTicket){
          status.textContent=error.message;add(status,'button','再試行').onclick=()=>page(offset)
        }return}
        if(mine!==ticket||request!==pageTicket)return
        pages.replaceChildren()
        download.disabled=false
        add(pages,'p','該当 '+current.total+' / '+(current.allCount??current.total)+' 件 · 集計の分母は絞り込み前の範囲です。')
        const table=add(pages,'table'), head=add(table,'tr')
        for(const label of ['要求','受入','義務','状態','実行記録','判断理由','checkpoint'])add(head,'th',label)
        for(const m of current.members){
          const row=add(table,'tr'), cell=add(row,'td'), b=add(cell,'button',m.requirementId+' · Compare')
          b.onclick=()=>{dialog.close();openRequirement?.(m.requirementId)}
          add(row,'td',m.acceptanceId);add(row,'td',m.obligationId||'—')
          add(row,'td',m.unknown?'適用未決':!m.inDenominator?'分母外':m.met?'充足':'未達')
          add(row,'td',m.execution?.state||'未記録')
          add(row,'td',m.reasons?.join(' / ')||'未記録')
          add(row,'td',m.checkpoints.map(c=>c.patternId+'/'+c.checkpointId).join(', ')||'—')
        }
        const prev=add(pages,'button','前へ'), next=add(pages,'button','次へ')
        prev.disabled=offset===0;next.disabled=current.nextOffset==null
        prev.onclick=()=>page(Math.max(0,offset-100));next.onclick=()=>page(current.nextOffset)
        status.textContent=''
      }
      filter.onchange=()=>{query.set('state',filter.value);page(0)}
      await page(0,detail)
      status.textContent=''
    }catch(error){if(mine===ticket){status.textContent=error.message;add(status,'button','再試行').onclick=()=>drill(metric,scope)}}
  }
  const options={onRun:load,onMetric:drill,openRequirement:id=>{dialog.close();openRequirement?.(id)}}
  async function load(run) {
    const mine = ++ticket
    loading=true
    content.inert=true
    status.textContent = '取得中…'
    try {
      const query = run ? '?run=' + encodeURIComponent(run) : ''
      const response = await fetch(`/api/browse/${snapshotId}/coverage-dashboard${query}`)
      if (!response.ok) throw Error('取得できません')
      const data = await response.json()
      if (mine !== ticket) return
      if (data.snapshotId !== snapshotId || (data.runId || '') !== (run || '')) throw Error('版またはrunが一致しません')
      aggregate=data
      renderDashboard(content, data, options)
      status.textContent = ''
    } catch (error) {
      if (mine !== ticket) return
      // Keep the last successful scope visible and restore its filter.
      const select=content.querySelector('[aria-label="run filter"]')
      if(select&&aggregate)select.value=aggregate.runId||''
      status.textContent = error.message+(aggregate?'。前回の集計を表示しています。':'')
      if (!status.querySelector('button')) add(status, 'button', '再試行').onclick = () => load(run)
    } finally {
      if(mine===ticket){loading=false;content.inert=false}
    }
  }
  dialog.onclose = () => { ticket++; dialog.remove() }
  dialog.showModal()
  load('')
}
