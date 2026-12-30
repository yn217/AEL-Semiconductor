export function createReviewSessionDrafts(storage, scope) {
  const key = scope.projectId != null
    ? 'sael:spec-review-drafts:v2:' + JSON.stringify([scope.projectId, scope.snapshotId, scope.profileId])
    : 'sael:spec-review-drafts:v1:' + JSON.stringify([scope.snapshotId, scope.profileId])
  function readAll() {
    try {
      const raw=storage.getItem(key) || '{}'
      if(raw.length>500000)return Object.create(null)
      const value = JSON.parse(raw)
      return value && typeof value === 'object' && !Array.isArray(value)
        ? Object.assign(Object.create(null),value) : Object.create(null)
    } catch { return Object.create(null) }
  }
  function writeAll(value) {
    try { storage.setItem(key, JSON.stringify(value)); return true } catch { return false }
  }
  return {
    save(ob, draft) {
      const all = readAll()
      if (!Object.hasOwn(all, ob.id) && Object.keys(all).length >= 100) return false
      if (typeof draft.reason !== 'string' || draft.reason.length > 2000) return false
      all[ob.id] = {digest:ob.targetDigest, version:ob.version, action:draft.action,
        reason:draft.reason, correctionOf:draft.correctionOf ?? null}
      return writeAll(all)
    },
    read(ob) {
      const item = readAll()[ob.id]
      if (!item || item.digest !== ob.targetDigest || item.version !== ob.version ||
          !['hold','approve','reject','request_revision','request_evidence'].includes(item.action) ||
          typeof item.reason !== 'string' || item.reason.length > 2000 ||
          !(item.correctionOf === null || item.correctionOf === ob.version)) return null
      return item
    },
    remove(ob) { const all = readAll(); delete all[ob.id]; return writeAll(all) },
    clear() { try { storage.removeItem(key) } catch {} }
  }
}

export function clearReviewSessionDrafts(storage) {
  try {
    const keys = []
    for (let i = 0; i < storage.length; i++) {
      const key = storage.key(i)
      if (key?.startsWith('sael:spec-review-drafts:v1:')||key?.startsWith('sael:spec-review-drafts:v2:')) keys.push(key)
    }
    for (const key of keys) storage.removeItem(key)
  } catch {}
}
