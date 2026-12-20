// Immutable source-line interval index. Subtree maxima let queries skip
// expired intervals even when an earlier interval spans the entire file.
export function createIntervalWindow(rows){
  const sorted=[...rows].sort((a,b)=>a.start-b.start||a.ordinal-b.ordinal)
  let base=1
  while(base<sorted.length)base*=2
  const ends=new Float64Array(base*2)
  for(let i=0;i<sorted.length;i++)ends[base+i]=sorted[i].end
  for(let i=base-1;i>0;i--)ends[i]=Math.max(ends[i*2],ends[i*2+1])
  return {query(first,last){
    if(first>last||!sorted.length)return []
    const matches=[], stack=[[1,0,base]]
    while(stack.length){
      const [node,lo,hi]=stack.pop()
      if(lo>=sorted.length||ends[node]<first||sorted[lo].start>last)continue
      if(hi-lo===1){matches.push(sorted[lo]);continue}
      const mid=(lo+hi)/2
      stack.push([node*2+1,mid,hi],[node*2,lo,mid])
    }
    return matches.sort((a,b)=>a.ordinal-b.ordinal)
  }}
}
