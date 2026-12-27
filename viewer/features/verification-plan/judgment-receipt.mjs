export function matchesJudgmentReceipt(judgment, payload) {
  return Boolean(judgment &&
    judgment.key === payload.key &&
    judgment.version === payload.version + 1 &&
    judgment.snapshotId === payload.snapshotId &&
    judgment.profileId === payload.profileId &&
    judgment.traceDigest === payload.traceDigest &&
    judgment.aspect === payload.aspect)
}