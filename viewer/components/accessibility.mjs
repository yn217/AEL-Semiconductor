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
  const enabled = tabs.filter(t=>!t.disabled&&!t.hidden&&t.getAttribute('aria-disabled')!=='true')
  const selected = enabled.find(t => t.getAttribute('aria-selected') === 'true') || enabled[0]
  if(panel&&!panel.id)panel.id=nextId('tabpanel')
  for (const tab of tabs) {
    tab.setAttribute('role', 'tab')
    tab.setAttribute('aria-selected', String(tab === selected))
    tab.tabIndex = tab === selected ? 0 : -1
    if (!tab.id) tab.id = nextId('tab')
    if (panel) tab.setAttribute('aria-controls', panel.id)
  }
  if (panel && selected) {
    panel.setAttribute('role', 'tabpanel')
    panel.setAttribute('aria-labelledby', selected.id)
  }
  const available=()=>[...bar.querySelectorAll('[data-tab-role="tab"]')]
    .filter(t=>!t.disabled&&!t.hidden&&t.getAttribute('aria-disabled')!=='true')
  const rove=target=>{
    if(!available().includes(target))return
    for(const tab of bar.querySelectorAll('[data-tab-role="tab"]'))tab.tabIndex=tab===target?0:-1
  }
  bar.onfocusin=event=>rove(event.target)
  bar.onkeydown = event => {
    if(event.defaultPrevented||event.isComposing||event.keyCode===229||event.altKey||event.ctrlKey||event.metaKey||event.shiftKey)return
    const current=available()
    const index = current.indexOf(bar.ownerDocument.activeElement)
    const target = tabKeyTarget(event.key, index, current.length)
    if (target === null) return
    event.preventDefault()
    rove(current[target])
    current[target].focus()
    current[target].click()
  }
  return tabs
}

// Preserve a keyed control when a synchronous repaint replaces its DOM node.
// A focus change made during the repaint takes precedence.
export function captureKeyedFocus(container) {
  const doc = container.ownerDocument
  const active = doc.activeElement
  const key = container.contains(active) ? active?.dataset?.focusKey : null
  return () => {
    if (!key || (doc.activeElement && doc.activeElement !== doc.body && doc.activeElement !== doc.documentElement)) return false
    const target = [...container.querySelectorAll('[data-focus-key]')]
      .find(node => node.dataset.focusKey === key && !node.disabled && !node.closest('[hidden]'))
    if (!target) return false
    target.focus({ preventScroll: true })
    return true
  }
}

// Move focus to a late-arriving element only if the user has not focused anything else.
export function focusIfIdle(element, doc = document) {
  const active = doc.activeElement
  if (active && active !== doc.body && active !== doc.documentElement) return false
  element.focus({ preventScroll: true })
  return true
}

// Recording may temporarily make a dialog inert or disable its action. Restore
// the action when possible, otherwise announce the result at the status region.
// Never move focus away from a control the user has since selected.
export function restoreDecisionFocus(origin, status, doc = document, destination = null) {
  if (!origin || !status?.isConnected) return false
  const active = doc.activeElement
  if (active && active !== doc.body && active !== doc.documentElement && active !== origin) return false
  const preferred = destination || origin
  const target = preferred.isConnected && !preferred.disabled && !preferred.closest?.('[hidden]') ? preferred : status
  if (target === status) status.tabIndex = -1
  if (active !== target) target.focus({preventScroll:true})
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

// Native dialogs restore focus in most browsers. This also covers dialogs opened
// from a transient menu, without moving focus away from a user who already moved it.
export function installDialogFocusRestoration(doc = document) {
  const openers = new WeakMap()
  const focus = event => {
    const dialog = event.target?.closest?.('dialog[open]')
    const previous = event.relatedTarget
    if (dialog && previous && !dialog.contains(previous)) openers.set(dialog, previous)
  }
  const close = event => {
    const dialog = event.target, opener = openers.get(dialog)
    if (!opener) return
    openers.delete(dialog)
    queueMicrotask(() => returnFocus(opener, dialog, doc))
  }
  doc.addEventListener('focusin', focus, true)
  doc.addEventListener('close', close, true)
  return () => {
    doc.removeEventListener('focusin', focus, true)
    doc.removeEventListener('close', close, true)
  }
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

export function applyGrid(table, { label, rowCount, startRow = 1, columnCount }) {
  table.setAttribute('role', 'grid')
  if (label) table.setAttribute('aria-label', label)
  if (Number.isInteger(rowCount) && rowCount >= 0) table.setAttribute('aria-rowcount', String(rowCount + 1))
  const headers = table.querySelectorAll('thead th')
  table.setAttribute('aria-colcount', String(Number.isInteger(columnCount) && columnCount >= 0 ? columnCount : headers.length))
  const rows = [...table.querySelectorAll('tr')]
  rows.forEach((row, i) => {
    row.setAttribute('role', 'row')
    row.setAttribute('aria-rowindex', String(row.parentElement?.tagName === 'THEAD' ? i + 1 : i + Math.max(1, startRow)))
    ;[...row.children].forEach((cell, j) => {
      cell.setAttribute('role', cell.tagName === 'TH' ? 'columnheader' : 'gridcell')
      cell.setAttribute('aria-colindex', String(j + 1))
    })
    if (row.parentElement?.tagName === 'TBODY') {
      if (!row.hasAttribute('aria-selected')) row.setAttribute('aria-selected', String(row.classList.contains('selected')))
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
    const eventCount = signal.eventCount ?? events.length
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
    if (eventCount > limit) {
      const row = body.insertRow()
      row.insertCell().textContent = signal.name
      const cell = row.insertCell()
      cell.colSpan = 3
      cell.textContent = '他 ' + (eventCount - limit) + ' 件は省略（波形の移動操作で確認）'
    }
  }
  table.append(body)
  return table
}

// docs/23 §2 design tokens and docs/78 §6.3 visibility rules.
export const TOKENS={
  // Resolved values of the semantic CSS variables in styles/style.css.
  light:{'surface.canvas':'#EDF2F6','surface.chrome':'#FFFFFF','surface.raised':'#F5F8FB','text.primary':'#182738','text.secondary':'#506379','line.border':'#CAD6E0','line.control':'#68798C','accent.trace':'#245C9C','status.pass':'#166534','status.warning':'#854D0E','status.fail':'#B42318','status.unknown':'#506379'},
  dark:{'surface.canvas':'#090F18','surface.chrome':'#101925','surface.raised':'#172433','text.primary':'#E1EBF5','text.secondary':'#9BAFC3','line.border':'#29394B','line.control':'#70859A','accent.trace':'#80B5FF','status.pass':'#6BE2B0','status.warning':'#FFC671','status.fail':'#F18D98','status.unknown':'#9BAFC3'}
}
export const TEXT_RATIO=4.5, NON_TEXT_RATIO=3

function channel(v){v/=255;return v<=0.03928?v/12.92:((v+0.055)/1.055)**2.4}
export function luminance(hex){
  const m=/^#([0-9a-f]{6})$/i.exec(hex)
  if(!m)return null
  const n=parseInt(m[1],16)
  return 0.2126*channel(n>>16)+0.7152*channel((n>>8)&255)+0.0722*channel(n&255)
}
export function contrastRatio(a,b){
  const la=luminance(a), lb=luminance(b)
  if(la===null||lb===null)return null
  return (Math.max(la,lb)+0.05)/(Math.min(la,lb)+0.05)
}

// Color is never the only cue: every state carries a symbol and a text label.
export const STATE_MARKERS={
  trace:{token:'accent.trace',symbol:'↔',label:'trace'},
  review:{token:'status.warning',symbol:'⚠',label:'要確認'},
  fail:{token:'status.fail',symbol:'✖',label:'FAIL'},
  pass:{token:'status.pass',symbol:'✔',label:'PASS'},
  unknown:{token:'status.unknown',symbol:'?',label:'未判定'}
}
export function stateMarker(state){
  return Object.hasOwn(STATE_MARKERS,state)?STATE_MARKERS[state]:STATE_MARKERS.unknown
}

// primary/secondary/search differ by number marker and line style, not color only.
export const RANGE_MARKERS={
  primary:{numbered:true,emphasis:'strong',underline:'solid',border:'solid'},
  secondary:{numbered:true,emphasis:'subtle',underline:'none',border:'dashed'},
  search:{numbered:false,emphasis:'none',underline:'dotted',border:'none'}
}
export function rangeMarker(role,index){
  if(!Object.hasOwn(RANGE_MARKERS,role))return null
  const m=RANGE_MARKERS[role]
  return {role,...m,number:m.numbered&&Number.isInteger(index)&&index>0?index:null}
}

const FORBIDDEN_DECORATION=/text-shadow|animation\s*:|@keyframes|drop-shadow|gradient\s*\(|box-shadow\s*:[^;}]*\b0(?:px)?\s+0(?:px)?\s+[1-9]/i
export function findForbiddenDecoration(css){
  return FORBIDDEN_DECORATION.test(css)
}

export function measureTokens(tokens=TOKENS){
  const rows=[]
  for(const [theme,t] of Object.entries(tokens)){
    for(const fg of ['text.primary','text.secondary','accent.trace','status.pass','status.warning','status.fail','status.unknown'])
      for(const bg of ['surface.canvas','surface.chrome','surface.raised'])
        rows.push({theme,fg,bg,kind:'text',target:TEXT_RATIO,ratio:contrastRatio(t[fg],t[bg])})
    // Decorative separators do not identify controls. Measure the control
    // boundary and trace indicator against the surfaces where they are used.
    for(const fg of ['accent.trace','line.control'])
      rows.push({theme,fg,bg:'surface.canvas',kind:'non-text',target:NON_TEXT_RATIO,ratio:contrastRatio(t[fg],t['surface.canvas'])})
  }
  return rows.map(r=>({...r,pass:r.ratio!==null&&r.ratio>=r.target}))
}
