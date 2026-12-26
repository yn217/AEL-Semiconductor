// Local review progress only. Opening or checking a reference never records a decision.
export function reviewEvidenceRefs(refs) {
  return [...new Set((Array.isArray(refs) ? refs : []).filter(ref => typeof ref === 'string' && ref.length))]
}

export function renderReviewEvidenceChecklist(container, row, openExcerpt) {
  container.replaceChildren()
  const refs = reviewEvidenceRefs(row?.refs)
  const heading = document.createElement('p')
  heading.textContent = '対象 ' + row.target + ' · version ' + (row.version ?? '未記録')
  const progress = document.createElement('p')
  progress.setAttribute('role','status')
  const checked = new Set()
  function update() {
    progress.textContent = refs.length
      ? '手動確認 ' + checked.size + ' / ' + refs.length + ' · 判断は別途記録してください。'
      : '根拠参照がありません。承認判断に必要な根拠は別途確認してください。'
  }
  container.append(heading,progress)
  for (const ref of refs) {
    const line = document.createElement('div')
    const open = document.createElement('button')
    open.type = 'button'; open.textContent = '原文を確認 · ' + ref
    const label = document.createElement('label')
    const box = document.createElement('input')
    box.type = 'checkbox'; box.disabled = true
    const state = document.createElement('span')
    state.textContent = ' 未表示'
    label.append(box, ' 確認した')
    open.onclick = async () => {
      open.disabled = true
      state.textContent = ' 取得中…'
      try {
        const shown = await openExcerpt(ref)
        if (!line.isConnected) return
        box.disabled = shown !== true
        if (shown !== true) { box.checked = false; checked.delete(ref); update() }
        state.textContent = shown === true ? ' 原文表示済み' : ' 原文未解決'
      } catch {
        if (line.isConnected) {
          box.disabled = true; box.checked = false; checked.delete(ref); update()
          state.textContent = ' 原文取得失敗'
        }
      } finally { open.disabled = false }
    }
    box.onchange = () => {
      if (box.checked) checked.add(ref)
      else checked.delete(ref)
      update()
    }
    line.append(open, label, state)
    container.append(line)
  }
  update()
}
