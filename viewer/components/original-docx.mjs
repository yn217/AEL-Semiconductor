// Read-only paragraph view of a hash-verified DOCX original.
export function showOriginalDocx(snapshot, artifact, unit, path, hash) {
  const dialog = document.createElement('dialog')
  dialog.className = 'original-docx-dialog'
  const title = document.createElement('h2')
  title.textContent = path + ' · 原DOCX段落'
  const status = document.createElement('p')
  status.setAttribute('role', 'status')
  const content = document.createElement('pre')
  content.tabIndex = 0
  const previous = document.createElement('button')
  const next = document.createElement('button')
  const close = document.createElement('button')
  previous.textContent = '前の段落'
  next.textContent = '次の段落'
  close.textContent = '閉じる'
  let controller
  async function load(number) {
    controller?.abort()
    controller = new AbortController()
    const active = controller
    previous.disabled = next.disabled = true
    status.textContent = '原本の版を確認しています'
    content.textContent = ''
    try {
      const response = await fetch('/api/document-paragraph/' + snapshot + '/' + artifact +
        '?unit=' + number, {signal: active.signal})
      if (!response.ok) throw Error('原本を取得できません。再読み込みしてください。')
      const data = await response.json()
      if (active !== controller) return
      if (data.documentHash !== hash || data.snapshotId !== snapshot) throw Error('原本の版が変わりました。')
      status.textContent = '段落 ' + data.unit + ' / ' + data.unitCount + ' · 版 ' + hash.slice(0, 12) +
        ' · 原本から抽出したテキスト'
      content.textContent = data.text
      previous.disabled = data.unit <= 1
      next.disabled = data.unit >= data.unitCount
      previous.onclick = () => load(data.unit - 1)
      next.onclick = () => load(data.unit + 1)
    } catch (error) {
      if (active === controller && error.name !== 'AbortError') status.textContent = error.message
    }
  }
  close.onclick = () => dialog.close()
  dialog.addEventListener('close', () => { controller?.abort(); dialog.remove() }, {once:true})
  dialog.append(title, status, content, previous, next, close)
  document.body.append(dialog)
  dialog.showModal()
  load(unit)
}
