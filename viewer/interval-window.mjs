// Immutable source-line interval index. Subtree maxima let queries skip
// expired intervals even when an earlier interval spans the entire file.
export function createIntervalWindow(rows){
  const sorted=[...rows].sort((a,b)=>a.start-b.start||a.ordinal-b.ordinal)
  let base=1
  while(base<sorted.length)base*=2
  const ends=new Float64Array(base*2)
  const ordinals=new Float64Array(base*2)
  ordinals.fill(Infinity)
  for(let i=0;i<sorted.length;i++){
    ends[base+i]=sorted[i].end
    ordinals[base+i]=sorted[i].ordinal
  }
  for(let i=base-1;i>0;i--){
    ends[i]=Math.max(ends[i*2],ends[i*2+1])
    ordinals[i]=Math.min(ordinals[i*2],ordinals[i*2+1])
  }
  // Visit matching leaves in input order. Consumers can stop after the
  // visible endpoint budget without materializing every overlapping range.
  function* iterate(first,last){
    if(first>last||!sorted.length)return
    const heap=[]
    const less=(a,b)=>ordinals[a.node]<ordinals[b.node]||
      (ordinals[a.node]===ordinals[b.node]&&a.lo<b.lo)
    function push(node,lo,hi){
      if(lo>=sorted.length||ends[node]<first||sorted[lo].start>last)return
      const item={node,lo,hi}
      let i=heap.length
      heap.push(item)
      while(i>0){
        const p=(i-1)>>1
        if(!less(item,heap[p]))break
        heap[i]=heap[p];i=p
      }
      heap[i]=item
    }
    function pop(){
      const top=heap[0], tail=heap.pop()
      if(heap.length){
        let i=0
        while(i*2+1<heap.length){
          let child=i*2+1
          if(child+1<heap.length&&less(heap[child+1],heap[child]))child++
          if(!less(heap[child],tail))break
          heap[i]=heap[child];i=child
        }
        heap[i]=tail
      }
      return top
    }
    push(1,0,base)
    while(heap.length){
      const {node,lo,hi}=pop()
      if(hi-lo===1){yield sorted[lo];continue}
      const mid=(lo+hi)/2
      push(node*2,lo,mid)
      push(node*2+1,mid,hi)
    }
  }
  return {iterate,query(first,last){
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
