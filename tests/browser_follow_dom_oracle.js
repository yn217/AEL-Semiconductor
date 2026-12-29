(id, expected) => {
  const spec = document.querySelector('#spec')
  const rtl = document.querySelector('#rtl')
  const visible = (pane, node) => {
    if (!pane || !node) return false
    const p = pane.getBoundingClientRect(), r = node.getBoundingClientRect()
    return r.width > 0 && r.height > 0 && r.bottom > p.top && r.top < p.bottom && r.right > p.left && r.left < p.right
  }
  if (!expected || document.querySelector('#jump')?.value !== id || document.querySelector('#links')?.dataset.owner !== id)
    return {ok:false, reason:'requirement identity'}
  const s = expected.spec
  const specRow = spec?.querySelector(`[data-source-artifact="${s.artifact}"][data-source-line="${s.line}"]`)
  if (!visible(spec, specRow) || !specRow.textContent.includes(s.text))
    return {ok:false, reason:'spec source range'}
  let found = false
  for (const mark of rtl?.querySelectorAll('mark[data-trace-paint]') || []) {
    if (!visible(rtl, mark)) continue
    const row = mark.closest('[data-source-line]')
    if (!expected.rtl.some(r => row?.dataset.sourceArtifact === r.artifact &&
        Number(row.dataset.sourceLine) === r.line && mark.textContent === r.text))
      return {ok:false, reason:'unexpected RTL range'}
    found = true
  }
  return found ? {ok:true} : {ok:false, reason:'no visible RTL range'}
}
