// A lost write response is ambiguous. Re-read the exact target before retrying.
export function matchesJudgmentReceipt(result,submitted){
  const context=result?.context,receipt=result?.judgments?.[submitted?.aspect]
  return !!context&&!!receipt&&typeof submitted?.key==='string'&&receipt.key===submitted.key&&
    receipt.version===submitted.version+1&&receipt.freshness==='CURRENT'&&
    ['snapshotId','profileId','traceId','traceDigest','instance','aspect','state']
      .every(field=>submitted[field]===undefined||receipt[field]===submitted[field])&&
    typeof submitted.reason==='string'&&receipt.reason===submitted.reason.trim()&&
    context.snapshotId===submitted.snapshotId&&context.profileId===submitted.profileId&&context.traceId===submitted.traceId
}
