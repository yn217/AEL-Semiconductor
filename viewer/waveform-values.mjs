// VCD changes are ordered by tick. Select the last change at or before the cursor.
export function valueAt(signal,tick) {
  const changes=signal.changes
  let lo=0,hi=changes.length
  while(lo<hi) {
    const mid=Math.floor((lo+hi)/2)
    if(BigInt(changes[mid][0])<=tick)lo=mid+1
    else hi=mid
  }
  return lo?changes[lo-1][1]:signal.initial
}
