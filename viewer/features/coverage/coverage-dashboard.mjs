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
    if (!slice || !slice.denominator) return { text: "—", reason: slice ? "denominator-unknown" : "not-measured" };
    return { text: `${slice.numerator}/${slice.denominator}`, reason: null };
  }

  return { state, setFilters, openMetric, cell };
}

const COLUMNS = [
  ['obligations', '義務数'], ['plan', '計画充足'], ['implementation', '実装リンク'],
  ['evaluated', '実行'], ['passed', 'PASS'], ['undecided', '未決'], ['excluded', '除外'],
]
const STATE = {complete: '充足', incomplete: '未達', unknown: '不明', count: ''}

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
  return {text: `${cell.numerator}/${cell.denominator} ${STATE[cell.state]}`, title: `${cell.percent}%`}
}

function tableRow(body, label, cells) {
  const tr = add(body, 'tr')
  add(tr, 'th', label).scope = 'row'
  for (const [key] of COLUMNS) {
    const {text, title} = cellText(cells[key])
    const td = add(tr, 'td', text)
    td.dataset.cell = key
    td.dataset.state = cells[key].state
    if (title) td.title = title
    if (cells[key].state === 'unknown') add(td, 'small', cells[key].reason, 'cov-reason')
  }
}

export function renderPlanTable(container, data) {
  const table = add(container, 'table')
  const head = add(add(table, 'thead'), 'tr')
  add(head, 'th', '要求 (IP: ' + (data.ip.id || '未判定') + ')')
  for (const [, label] of COLUMNS) add(head, 'th', label)
  const body = add(table, 'tbody')
  tableRow(body, 'IP全体 (' + data.profileId + ')', data.total)
  for (const row of data.rows) tableRow(body, row.id || '義務なし', row)
  return table
}

export function renderDashboard(container, data, {onRun} = {}) {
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
    plan: () => renderPlanTable(panel, data),
    measured: () => add(panel, 'p', data.measured.state === 'measured'
      ? `実測 ${data.measured.count} 件 (metric/instance/bin別は実測一覧で確認)`
      : '未測定。0 hitではありません。'),
  }
  const buttons = {}
  function show(name) {
    panel.replaceChildren()
    for (const [key, button] of Object.entries(buttons)) button.setAttribute('aria-selected', String(key === name))
    views[name]()
  }
  for (const [name, label] of [['plan', '計画・実行'], ['measured', '測定coverage']]) {
    const button = add(tabs, 'button', label)
    button.setAttribute('role', 'tab')
    button.onclick = () => show(name)
    buttons[name] = button
  }
  show('plan')
}

export async function openCoverageDashboard(snapshotId) {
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
  async function load(run) {
    const mine = ++ticket
    status.textContent = '取得中…'
    try {
      const query = run ? '?run=' + encodeURIComponent(run) : ''
      const response = await fetch(`/api/browse/${snapshotId}/coverage-dashboard${query}`)
      if (!response.ok) throw Error('取得できません')
      const data = await response.json()
      if (mine !== ticket) return
      if (data.snapshotId !== snapshotId || (data.runId || '') !== (run || '')) throw Error('版またはrunが一致しません')
      renderDashboard(content, data, {onRun: load})
      status.textContent = ''
    } catch (error) {
      if (mine !== ticket) return
      status.textContent = error.message
      if (!status.querySelector('button')) add(status, 'button', '再試行').onclick = () => load(run)
    }
  }
  dialog.onclose = () => { ticket++; dialog.remove() }
  dialog.showModal()
  load('')
}
