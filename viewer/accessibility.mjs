// Focus and ARIA helpers (docs/78 §6.2). Pure where possible so they can be tested without a browser.

// Roving-tabindex arrow handling for a horizontal tablist. Returns the next index, or null when the key is not handled.
export function tabKeyTarget(key, index, count) {
  if (!Number.isInteger(index) || !Number.isInteger(count) || count < 1 || index < 0 || index >= count) return null
  if (key === 'ArrowRight') return (index + 1) % count
  if (key === 'ArrowLeft') return (index - 1 + count) % count
  if (key === 'Home') return 0
  if (key === 'End') return count - 1
  return null
}

let serial = 0
export function nextId(prefix) { return prefix + '-' + (++serial) }

// Make the buttons marked data-tab-role="tab" a WAI-ARIA tablist. Other children (close, add) stay ordinary buttons.
export function applyTablist(bar, label, panel) {
  bar.setAttribute('role', 'tablist')
  bar.setAttribute('aria-label', label)
  const tabs = [...bar.querySelectorAll('[data-tab-role="tab"]')]
  const selected = tabs.find(t => t.getAttribute('aria-selected') === 'true') || tabs[0]
  for (const tab of tabs) {
    tab.setAttribute('role', 'tab')
    tab.tabIndex = tab === selected ? 0 : -1
    if (!tab.id) tab.id = nextId('tab')
    if (panel) tab.setAttribute('aria-controls', panel.id)
  }
  if (panel && selected) {
    panel.setAttribute('role', 'tabpanel')
    panel.setAttribute('aria-labelledby', selected.id)
  }
  bar.onkeydown = event => {
    const index = tabs.indexOf(document.activeElement)
    const target = tabKeyTarget(event.key, index, tabs.length)
    if (target === null) return
    event.preventDefault()
    tabs[target].focus()
    tabs[target].click()
  }
  return tabs
}

// Move focus to a late-arriving element only if the user has not focused anything else.
export function focusIfIdle(element, doc = document) {
  const active = doc.activeElement
  if (active && active !== doc.body && active !== doc.documentElement) return false
  element.focus({ preventScroll: true })
  return true
}

// Return focus to the opener after a popup closes; never steal it when the user already moved elsewhere.
export function returnFocus(opener, closedContainer, doc = document) {
  if (!opener || !opener.isConnected || opener.closest('[hidden]')) return false
  const active = doc.activeElement
  if (active && active !== doc.body && !closedContainer?.contains(active)) return false
  opener.focus({ preventScroll: true })
  return true
}

// Announce a status only when it settles and changes. While loading, aria-busy suppresses live announcements.
export function setStatus(region, text, { loading = false } = {}) {
  if (loading) {
    region.setAttribute('aria-busy', 'true')
    return false
  }
  region.setAttribute('aria-busy', 'false')
  if (region.textContent === text) return false
  region.textContent = text
  return true
}

export function applyGrid(table, { label, rowCount }) {
  table.setAttribute('role', 'grid')
  if (label) table.setAttribute('aria-label', label)
  if (Number.isInteger(rowCount) && rowCount >= 0) table.setAttribute('aria-rowcount', String(rowCount + 1))
  const headers = table.querySelectorAll('thead th')
  table.setAttribute('aria-colcount', String(headers.length))
  const rows = [...table.querySelectorAll('tr')]
  rows.forEach((row, i) => {
    row.setAttribute('role', 'row')
    row.setAttribute('aria-rowindex', String(i + 1))
    ;[...row.children].forEach((cell, j) => {
      cell.setAttribute('role', cell.tagName === 'TH' ? 'columnheader' : 'gridcell')
      cell.setAttribute('aria-colindex', String(j + 1))
    })
    if (row.parentElement?.tagName === 'TBODY') {
      row.setAttribute('aria-selected', String(row.classList.contains('selected')))
    }
  })
}

// Canvas views need an equivalent table. events: [[tick, value], ...]; truncated rows are reported, not hidden.
export function buildSignalTable(signals, formatValue, limit = 20) {
  const table = document.createElement('table')
  table.setAttribute('aria-label', '波形の値変化（表）')
  table.innerHTML = '<thead><tr><th scope="col">信号</th><th scope="col">幅</th><th scope="col">tick</th><th scope="col">値</th></tr></thead>'
  const body = document.createElement('tbody')
  for (const signal of signals || []) {
    const events = signal.events || []
    if (!events.length) {
      const row = body.insertRow()
      row.insertCell().textContent = signal.name
      row.insertCell().textContent = String(signal.width ?? '')
      row.insertCell().textContent = '—'
      row.insertCell().textContent = '区間内の変化なし'
      continue
    }
    for (const [tick, value] of events.slice(0, limit)) {
      const row = body.insertRow()
      row.insertCell().textContent = signal.name
      row.insertCell().textContent = String(signal.width ?? '')
      row.insertCell().textContent = String(tick)
      row.insertCell().textContent = value === null ? 'unknown' : formatValue(value, signal.width)
    }
    if (events.length > limit) {
      const row = body.insertRow()
      row.insertCell().textContent = signal.name
      const cell = row.insertCell()
      cell.colSpan = 3
      cell.textContent = '他 ' + (events.length - limit) + ' 件は省略（波形の移動操作で確認）'
    }
  }
  table.append(body)
  return table
}
