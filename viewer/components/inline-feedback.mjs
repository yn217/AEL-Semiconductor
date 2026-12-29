const kinds = Object.freeze({info:'情報', pending:'処理中', success:'保存完了', warning:'注意', error:'失敗', conflict:'版競合'})

// Keep the live region mounted so updates can be announced without moving focus.
export function setInlineFeedback(element, kind, message) {
  if (!Object.hasOwn(kinds, kind)) throw new TypeError('Unknown feedback kind')
  element.classList.add('inline-feedback')
  element.dataset.feedbackKind = kind
  element.setAttribute('role', kind === 'error' || kind === 'conflict' ? 'alert' : 'status')
  element.textContent = `${kinds[kind]} · ${message}`
}
