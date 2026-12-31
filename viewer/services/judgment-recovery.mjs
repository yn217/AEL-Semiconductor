// A lost write response is ambiguous. Re-read the exact target before retrying.
export function matchesJudgmentReceipt(receipt,submitted){
  return !!receipt&&!!submitted&&typeof submitted.key==='string'&&receipt.key===submitted.key&&
    receipt.version===submitted.version+1&&receipt.freshness==='CURRENT'&&
    ['snapshotId','profileId','traceId','traceDigest','instance','aspect','state']
      .every(field=>submitted[field]===undefined||receipt[field]===submitted[field])&&
    (submitted.reason===undefined||typeof submitted.reason==='string'&&
      typeof receipt.reason==='string'&&receipt.reason.trim()===submitted.reason.trim())
}
