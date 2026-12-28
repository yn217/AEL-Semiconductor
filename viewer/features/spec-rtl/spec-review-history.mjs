import {informationSection} from '../../components/information-priority.mjs'

export function renderReviewHistory(container, ob, {post, snapshot, onCorrect}) {
  const section = document.createElement('section')
  const open = document.createElement('button')
  open.type = 'button'
  open.textContent = '判断履歴'
  const list = document.createElement('div')
  section.append(open, list)
  container.append(informationSection(document,{level:'L3',label:'判断履歴と訂正',content:section}))
  let cursor = null, loaded = false
  async function load() {
    open.disabled = true
    try {
      const data = await post({operation:'history', snapshotId:snapshot.snapshotId,
        profileId:snapshot.profileId, targetId:ob.targetId, kind:ob.reviewKind,
        targetDigest:ob.targetDigest, before:cursor})
      if (!section.isConnected) return
      if (!loaded) list.replaceChildren()
      loaded = true
      if (!data.items.length) list.textContent = '記録はありません。'
      for (const item of data.items) {
        const row = document.createElement('p')
        row.textContent = 'v' + item.version + ' · ' + (item.action || item.state) +
          ' · ' + (item.reviewer || '') + ' · ' + (item.recordedAt || '') +
          (item.correctionOf ? ' · v' + item.correctionOf + ' の訂正' : '') +
          ' · ' + (item.reason || '')
        list.append(row)
      }
      cursor = data.next
      open.hidden = cursor === null
      open.textContent = '古い判断を表示'
    } catch (error) {
      list.textContent = error.message
    } finally {
      open.disabled = false
    }
  }
  open.onclick = load
  if (ob.version > 0) {
    const correct = document.createElement('button')
    correct.type = 'button'
    correct.textContent = '現判断を訂正'
    correct.onclick = () => onCorrect(ob)
    section.append(correct)
  }
}
