import {mountComparisonLayout} from '../workflow/comparison-layout.mjs'

// Read-only review. Decisions belong to the separate human review workflow.
export function setupAiSpecReview(button, {request, snapshot}) {
  const dialog = document.createElement('dialog')
  dialog.className = 'decision-preview spec-review-dialog'
  dialog.innerHTML = `<header><strong>AI 仕様書レビュー</strong><button data-close>閉じる</button></header>
    <p>AI の結果は候補です。正本と承認状態は変更されません。</p>
    <label>レビュー計画 <select data-plans></select></label>
    <p data-status role="status"></p>
    <div class="spec-review-workspace"><aside class="spec-review-queue">
      <strong>対象と観点</strong><section data-queue></section>
      <nav><button data-prev>前へ</button><button data-next>次へ</button></nav></aside>
      <section class="spec-review-main" data-detail></section></div>`
  document.body.append(dialog)
  const el = name => dialog.querySelector('[data-' + name + ']')
  const node = (tag, text) => {
    const n = document.createElement(tag)
    n.textContent = text
    return n
  }
  let plan = '', offset = 0, next = null, generation = 0
  async function get(params = {}) {
    const query = new URLSearchParams({snapshot: snapshot.snapshotId, profile: snapshot.profileId, ...params})
    const response = await request('/api/v1/ai-spec-review' + (query.size ? '?' + query : ''))
    const data = await response.json()
    if (!response.ok) throw Error(data.message || 'レビューを取得できません。')
    return data
  }
  function showError(error, ticket) {
    if (ticket === generation) el('status').textContent = error.message
  }
  async function loadPage() {
    const ticket = ++generation
    el('detail').replaceChildren()
    el('queue').replaceChildren()
    el('prev').disabled = el('next').disabled = true
    if (!plan) return
    try {
      const data = await get({plan, offset})
      if (ticket !== generation) return
      if (data.state === 'stale') {
        el('status').textContent = '版または観点が変わったため、この計画は失効しています。'
        return
      }
      const queue = data.queue
      el('status').textContent = queue.state + ' · ' +
        Object.entries(queue.counts).map(([s, n]) => s + ' ' + n).join(' · ')
      const targets = new Map()
      for (const item of queue.items) {
        if (!targets.has(item.targetKey)) targets.set(item.targetKey, {key: item.key, roles: []})
        targets.get(item.targetKey).roles.push(item.role + ': ' + item.state)
      }
      for (const [id, item] of targets) {
        const row = node('button', item.key.targetId + ' · ' + item.key.ruleId + ' · ' + item.roles.join(' / '))
        row.type = 'button'
        row.onclick = () => loadDetail(id)
        el('queue').append(row)
      }
      next = queue.next
      el('prev').disabled = offset === 0
      el('next').disabled = next === null
    } catch (error) { showError(error, ticket) }
  }
  async function loadDetail(target) {
    const ticket = ++generation
    try {
      const data = await get({plan, target})
      if (ticket !== generation) return
      if (data.state === 'stale') { await loadPage(); return }
      const detail = data.detail
      const source = document.createElement('section')
      const candidates = document.createElement('section')
      source.append(node('h3', '原文根拠'))
      candidates.append(node('h3', detail.key.ruleId + ' · ' + detail.state))
      for (const [id, anchor] of Object.entries(detail.anchors)) {
        source.append(node('p', id), node('pre', anchor.text ?? '原文を確認できません。'))
        if (anchor.text === null) continue
        const jump = node('button', '原文へ移動 · L' + anchor.startLine)
        jump.onclick = () => {
          dialog.close()
          const {startLine, startColumn, endLine, endColumn} = anchor
          window.dispatchEvent(new CustomEvent('sael:source-jump', {detail: {
            artifact: anchor.artifactRef, hash: anchor.artifactHash,
            span: {startLine, startColumn, endLine, endColumn}, search: true,
            sourceContext: {snapshotId: snapshot.snapshotId, profileId: snapshot.profileId}
          }}))
        }
        source.append(jump)
      }
      for (const [role, side] of Object.entries(detail.sides)) {
        candidates.append(node('h4', role + ' · ' + side.state))
        for (const finding of side.findings) {
          candidates.append(node('p', finding.classification + ' · ' + finding.rationale))
          if (finding.counterexample) candidates.append(node('pre', JSON.stringify(finding.counterexample, null, 2)))
          if (finding.alternativeInterpretations?.length)
            candidates.append(node('p', finding.alternativeInterpretations.join(' / ')))
          if (finding.missingUnits?.length) candidates.append(node('p', '未取得 · ' + finding.missingUnits.join(', ')))
        }
      }
      const layout = document.createElement('div')
      layout.append(source, candidates)
      mountComparisonLayout(document, layout, [source, candidates], {initial: 'horizontal'})
      el('detail').replaceChildren(layout)
      el('detail').append(node('p', detail.attempts.map(a =>
        a.role + ' #' + a.attempt + ' · ' + a.modelVersion + ' / ' + a.promptVersion + ' · ' + a.state).join(' | ')))
    } catch (error) { showError(error, ticket) }
  }
  el('close').onclick = () => dialog.close()
  el('plans').onchange = () => { plan = el('plans').value; offset = 0; loadPage() }
  el('prev').onclick = () => { offset = Math.max(0, offset - 50); loadPage() }
  el('next').onclick = () => { if (next !== null) { offset = next; loadPage() } }
  button.onclick = async () => {
    if (!dialog.open) dialog.showModal()
    const ticket = ++generation
    try {
      const data = await get()
      if (ticket !== generation) return
      el('plans').replaceChildren()
      for (const item of data.plans) {
        const option = node('option', item.plan.id + (item.stale ? ' · stale' : ''))
        option.value = item.plan.id
        el('plans').append(option)
      }
      plan = el('plans').value
      offset = 0
      if (!plan) {
        el('queue').replaceChildren()
        el('detail').replaceChildren()
        el('status').textContent = '保存されたレビュー計画はありません。'
      } else await loadPage()
    } catch (error) { showError(error, ticket) }
  }
  return dialog
}
