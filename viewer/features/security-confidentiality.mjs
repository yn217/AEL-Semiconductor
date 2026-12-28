// Local diagnostics preview. No automatic export, network calls or persistent storage.
const privateKeys = new Set(['authorization','proxyauthorization','cookie','setcookie','apikey','accesstoken',
  'refreshtoken','session','sessiontoken','password','secret','credentials','token','source','sourcebody','prompt','input','body'])
const redacted = '[REDACTED]'
export function diagnosticPreview(entries, secrets = []) {
  if (!Array.isArray(entries)) throw Error('診断項目を取得できません。')
  function clean(value, depth = 0) {
    if (depth > 16) return redacted
    if (Array.isArray(value)) return value.map(v => clean(v, depth + 1))
    if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).map(([k,v]) =>
      [k, privateKeys.has(k.toLowerCase().replace(/[^a-z0-9]/g, '')) ? redacted : clean(v, depth + 1)]))
    if (typeof value !== 'string') return value
    for (const secret of secrets) if (typeof secret === 'string' && secret) value = value.split(secret).join(redacted)
    return value.replace(/\b((?:authorization|proxy-authorization)\s*[:=]\s*)(?:basic|bearer)\s+[^\s,;]+/gi, '$1'+redacted)
      .replace(/\bbearer\s+[A-Za-z0-9._~+/=-]{8,}/gi, 'Bearer '+redacted)
      .replace(/\bsk-[A-Za-z0-9_-]{8,}/g, redacted)
      .replace(/([?&](?:token|session|key|api_key|apikey)=)[^\s&"']+/gi, '$1'+redacted)
      .replace(/(\btoken\s*[:=]\s*)[^\s,;&"'}]+/gi, '$1'+redacted)
      .replace(/(\b(?:api[_-]?key|access[_-]?token|password|secret|session)\b["']?\s*[:=]\s*["']?)[^\s,;&"'}]+/gi, '$1'+redacted)
  }
  let changed = 0
  const lines = entries.map(entry => {
    const safe = clean(entry)
    if (JSON.stringify(safe) !== JSON.stringify(entry)) changed++
    return typeof safe === 'string' ? safe : JSON.stringify(safe)
  })
  return {lines, lineCount:lines.length, redactedLineCount:changed, written:false, requiresConfirmation:true}
}

export function mountSecurityPreview(root, {getEntries}) {
  const doc = root.ownerDocument, element = (tag, text) => {
    const node = doc.createElement(tag); node.textContent = text; return node
  }
  const preview = element('button', '診断プレビュー'), output = element('pre', ''),
    status = element('p', ''), save = element('button', '確認した診断を保存')
  preview.type = save.type = 'button'; save.disabled = true; status.setAttribute('role','status')
  let current = null
  preview.onclick = () => {
    current = null; save.disabled = true; output.textContent = ''
    try {
      const result = diagnosticPreview(getEntries())
      current = result.lines.join('\n'); output.textContent = current
      status.textContent = `診断 ${result.lineCount} 件 · redaction ${result.redactedLineCount} 件。保存前に内容を確認してください。`
      save.disabled = false
    } catch (error) { status.textContent = error.message }
  }
  save.onclick = () => {
    if (current === null) return
    const url = URL.createObjectURL(new Blob([current], {type:'text/plain;charset=utf-8'}))
    const link = element('a', ''); link.href = url; link.download = 'sael-diagnostics.txt'
    doc.body.append(link); link.click(); link.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000)
    status.textContent = 'ローカル保存を要求しました。外部送信は行いません。'
  }
  root.append(preview, status, output, save)
  return {dispose() { current = null; root.replaceChildren() }}
}
