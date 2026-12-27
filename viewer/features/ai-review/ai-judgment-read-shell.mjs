// EXT-156 candidate shell. Reuses the judgment list and placement rules.
// The caller supplies already validated local judgments and an evidence handler.
import {renderJudgmentList} from './ai-judgment-list.mjs'
import {aiDockPlacement} from './ai-dock-placement.mjs'

export function createJudgmentReadShell(doc, workspace, snapshot, onEvidence) {
  const area = workspace.parentElement
  if (!area) throw new Error('Comparison workspace must have a parent')
  const panel = doc.createElement('aside')
  panel.setAttribute('aria-label', 'AI判断と根拠')
  panel.hidden = true
  let rows = [], target = null, preferred = 'bottom'
  const makeButton = (label, action) => {
    const button = doc.createElement('button')
    button.type = 'button'
    button.textContent = label
    button.onclick = action
    return button
  }
  function layout(availableWidth, minimumWorkspace = 776) {
    const placement = aiDockPlacement(preferred, availableWidth, minimumWorkspace)
    panel.dataset.placement = placement
    // Move only the panel. Keep the comparison workspace and its contents intact.
    const anchor = placement === 'right' ? workspace : area
    if (anchor.nextElementSibling !== panel) anchor.after(panel)
    return placement
  }
  function render() {
    const header = doc.createElement('header')
    const title = doc.createElement('strong')
    title.textContent = 'AI判断と根拠 · 承認とは別管理'
    header.append(title,
      makeButton('右', () => { preferred = 'right'; layout(workspace.parentElement.getBoundingClientRect().width) }),
      makeButton('下', () => { preferred = 'bottom'; layout(workspace.parentElement.getBoundingClientRect().width) }),
      makeButton('閉じる', () => { panel.hidden = true }))
    const selected = rows.filter(r => r.requirementId === target)
    panel.replaceChildren(header, renderJudgmentList(doc, selected, {onEvidence}))
  }
  return {
    panel, layout,
    show() { panel.hidden = false; layout(area.getBoundingClientRect().width); render() },
    select(id) { target = id; render() },
    setResults(input) {
      if (!Array.isArray(input)) throw new TypeError('Judgments must be an array')
      rows = input.filter(r => r && r.snapshotId === snapshot.snapshotId &&
        r.profileId === snapshot.profileId && typeof r.requirementId === 'string')
      render()
    }
  }
}
