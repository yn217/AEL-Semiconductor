export function setupSpecReview(button, {request, snapshot, getRequirement}) {
  const dialog = document.createElement('dialog')
  dialog.className = 'decision-preview'
  dialog.innerHTML = `<header><strong>仕様レビュー</strong><button data-close>閉じる</button></header>
    <label>判断種類 <select data-kind></select></label>
    <p data-status role="status"></p>
    <section data-queue></section>
    <nav><button data-prev>前へ</button><button data-next>次へ</button></nav>
    <section data-detail></section>
    <form data-form>
      <label>判断 <select data-action>
        <option value="hold">保留</option><option value="approve">承認</option>
        <option value="reject">却下</option><option value="request_revision">修正要求</option>
        <option value="request_evidence">根拠追加要求</option>
      </select></label>
      <label>理由 <textarea data-reason maxlength="2000"></textarea></label>
      <label><input type="checkbox" data-confirm> 対象版・原文・判断範囲を確認</label>
      <button data-save disabled>判断を記録</button>
    </form>`
  document.body.append(dialog)
  const el = name => dialog.querySelector('[data-' + name + ']')
  let offset = 0, next = null, selected = null, page = null, generation = 0, previewGeneration = 0, busy = false
  const drafts = new Map()
  async function post(body) {
    const response = await request('/api/v1/spec-review', {
      method:'POST', headers:{'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
      body:JSON.stringify(body)
    })
    const data = await response.json()
    if (!response.ok) throw Error(data.message || '仕様レビューを取得できません')
    return data
  }
  function update() {
    el('save').disabled = busy || !selected || !el('confirm').checked ||
      (el('action').value !== 'approve' && !el('reason').value.trim()) ||
      (el('action').value === 'approve' && !selected.anchors.length)
  }
  function choose(item) {
    selected = item
    previewGeneration++
    const ob = item.obligation
    const detail = el('detail')
    detail.replaceChildren()
    const title = document.createElement('h3')
    title.textContent = ob.targetId + ' · ' + item.title
    const text = document.createElement('p')
    text.textContent = item.statement
    const state = document.createElement('p')
    state.textContent = ob.reviewKind + ' · ' + ob.state + ' · v' + ob.version + ' · ' + ob.targetDigest
    detail.append(title, text, state)
    const preview = document.createElement('pre')
    preview.setAttribute('aria-label', '原文抜粋')
    async function excerpt(anchor) {
      const ticket = ++previewGeneration
      preview.textContent = '原文取得中…'
      try {
        const span = anchor.span
        const end = Math.min(span.endLine, span.startLine + 7)
        const path = [anchor.artifact, anchor.hash, span.startLine, span.startColumn,
          end, end === span.endLine ? span.endColumn : 1].join('/')
        const response = await request('/api/range/' + path)
        if (!response.ok) throw Error('原文を取得できません')
        const result = await response.json()
        if (ticket === previewGeneration) preview.textContent = result.text
      } catch (error) {
        if (ticket === previewGeneration) preview.textContent = error.message
      }
    }
    for (const anchor of item.anchors) {
      const inspect = document.createElement('button')
      inspect.textContent = anchor.id + ' を比較'
      inspect.disabled = !anchor.hash
      inspect.onclick = () => excerpt(anchor)
      detail.append(inspect)
      const jump = document.createElement('button')
      jump.textContent = anchor.id + ' · L' + anchor.span.startLine
      jump.onclick = () => {
        dialog.close()
        window.dispatchEvent(new CustomEvent('sael:source-jump', {detail:{
          artifact:anchor.artifact, span:anchor.span, search:true, relatedIds:[ob.targetId]
        }}))
      }
      detail.append(jump)
    }
    detail.append(preview)
    if (item.anchors[0]?.hash) excerpt(item.anchors[0])
    else preview.textContent = '原文位置は未解決です。'
    const draft = drafts.get(ob.id)
    el('action').value = draft?.action || 'hold'
    el('reason').value = draft?.reason ?? ob.reason ?? ''
    el('confirm').checked = false
    update()
  }
  async function load(start = 0) {
    const ticket = ++generation
    selected = null
    el('detail').replaceChildren()
    el('queue').replaceChildren()
    el('status').textContent = '取得中…'
    update()
    try {
      const result = await post({operation:'page', snapshotId:snapshot.snapshotId,
        profileId:snapshot.profileId, kind:el('kind').value || 'source_quality', offset:start})
      if (ticket !== generation) return
      page = result; offset = start; next = result.next
      if (!el('kind').options.length) {
        for (const kind of result.kinds) el('kind').add(new Option(kind, kind))
      }
      el('status').textContent = result.total + ' 件 · ' + result.profileId
      for (const item of result.items) {
        const row = document.createElement('button')
        row.textContent = item.obligation.targetId + ' · ' + item.title + ' · ' + item.obligation.state
        row.onclick = () => choose(item)
        el('queue').append(row)
      }
      const initial = result.items.find(item => item.obligation.targetId === getRequirement?.()) || result.items[0]
      if (initial) choose(initial)
      el('prev').disabled = !offset
      el('next').disabled = next === null
    } catch (error) {
      if (ticket === generation) el('status').textContent = error.message
    }
  }
  el('kind').onchange = () => load()
  el('prev').onclick = () => load(Math.max(0, offset - 50))
  el('next').onclick = () => { if (next !== null) load(next) }
  el('close').onclick = () => dialog.close()
  el('form').oninput = () => {
    if (!selected) return
    drafts.set(selected.obligation.id, {action:el('action').value, reason:el('reason').value, key:crypto.randomUUID()})
    el('confirm').checked = false
    update()
  }
  el('confirm').onchange = update
  el('form').onsubmit = async event => {
    event.preventDefault()
    if (el('save').disabled || !selected) return
    const ob = selected.obligation, action = el('action').value
    const draft = drafts.get(ob.id) || {action, reason:el('reason').value, key:crypto.randomUUID()}
    drafts.set(ob.id, draft)
    busy = true; dialog.inert = true; update()
    try {
      await post({operation:'write', decision:{snapshotId:snapshot.snapshotId, profileId:snapshot.profileId,
        targetId:ob.targetId, targetDigest:ob.targetDigest, kind:ob.reviewKind, version:ob.version,
        action, reason:el('reason').value, approvedScope:action === 'approve' ? [ob.reviewKind] : null,
        key:draft.key, confirmed:true}})
      drafts.delete(ob.id)
      await load(offset)
      el('status').textContent = '判断を記録しました。'
    } catch (error) {
      el('status').textContent = error.message + ' · 入力を保持しています。'
      el('confirm').checked = false
    } finally {
      busy = false; dialog.inert = false; update()
    }
  }
  button.onclick = () => { dialog.showModal(); load() }
  dialog.showModal()
  load()
}
