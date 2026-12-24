// Immutable source-line interval index. Subtree maxima let queries skip
// expired intervals even when an earlier interval spans the entire file.
export function createIntervalWindow(rows){
  return intervalWindowFromSorted([...rows].sort(compareRows))
}

const compareRows=(a,b)=>a.start-b.start||a.ordinal-b.ordinal

// Bound sorting, merging and tree construction for large interactive indexes.
export async function createIntervalWindowCooperatively(rows,yieldControl,stopped=()=>false){
  const check=()=>{if(stopped())throw Error('Index cancelled')}
  // Source anchors commonly arrive in source order. Avoid allocating runs
  // and repeatedly merging the same ordered rows in that case.
  let ordered=true, radix=true, maxStart=0
  for(let i=1;i<rows.length;i++){
    if(compareRows(rows[i-1],rows[i])>0)ordered=false
    if(!(rows[i-1].ordinal<rows[i].ordinal))radix=false
    const start=rows[i].start
    if(!Number.isInteger(start)||start<0||start>0xffffffff)radix=false
    else if(start>maxStart)maxStart=start
    if(i%4096===0){check();await yieldControl()}
  }
  if(rows.length){
    const start=rows[0].start
    if(!Number.isInteger(start)||start<0||start>0xffffffff)radix=false
    else if(start>maxStart)maxStart=start
  }
  let runs=ordered?[rows]:[]
  if(!ordered&&radix){
    // Input ordinals are increasing, so a stable sort by start preserves
    // the ordinal tie-break. Skip high digits that are zero for every row.
    let input=rows
    const passes=maxStart>=2**22?3:maxStart>=2**11?2:1
    const buffers=[new Array(rows.length)]
    if(passes>1)buffers.push(new Array(rows.length))
    for(let pass=0;pass<passes;pass++){
      const shift=pass*11, counts=new Uint32Array(2048), output=buffers[pass%2]
      for(let i=0;i<input.length;i++){
        counts[(input[i].start>>>shift)&2047]++
        if(i%8192===8191){check();await yieldControl()}
      }
      let offset=0
      for(let i=0;i<counts.length;i++){const n=counts[i];counts[i]=offset;offset+=n}
      for(let i=0;i<input.length;i++){
        const row=input[i], digit=(row.start>>>shift)&2047
        output[counts[digit]++]=row
        if(i%8192===8191){check();await yieldControl()}
      }
      input=output
    }
    runs=[input]
  }
  if(!ordered&&!radix)for(let i=0;i<rows.length;i+=2048){
    check();runs.push(rows.slice(i,i+2048).sort(compareRows));await yieldControl()
  }
  async function merge(a,b){
    const out=[];let i=0,j=0
    while(i<a.length||j<b.length){
      out.push(j>=b.length||(i<a.length&&compareRows(a[i],b[j])<=0)?a[i++]:b[j++])
      if(out.length%4096===0){check();await yieldControl()}
    }
    return out
  }
  while(runs.length>1){
    const next=[]
    for(let i=0;i<runs.length;i+=2)next.push(i+1<runs.length?await merge(runs[i],runs[i+1]):runs[i])
    runs=next
  }
  check()
  const sorted=runs[0]||[]
  let base=1
  while(base<sorted.length)base*=2
  const ends=new Float64Array(base*2),ordinals=new Float64Array(base*2)
  ordinals.fill(Infinity)
  for(let i=0;i<sorted.length;i++){
    ends[base+i]=sorted[i].end;ordinals[base+i]=sorted[i].ordinal
    if(i%4096===4095){check();await yieldControl()}
  }
  for(let i=base-1;i>0;i--){
    ends[i]=Math.max(ends[i*2],ends[i*2+1])
    ordinals[i]=Math.min(ordinals[i*2],ordinals[i*2+1])
    if(i%4096===0){check();await yieldControl()}
  }
  check()
  return intervalWindowFromSorted(sorted,{base,ends,ordinals})
}

function intervalWindowFromSorted(sorted,prepared=null){
  let base=1
  while(base<sorted.length)base*=2
  const ends=prepared?.ends||new Float64Array(base*2)
  const ordinals=prepared?.ordinals||new Float64Array(base*2)
  if(!prepared){
    ordinals.fill(Infinity)
    for(let i=0;i<sorted.length;i++){
      ends[base+i]=sorted[i].end
      ordinals[base+i]=sorted[i].ordinal
    }
    for(let i=base-1;i>0;i--){
      ends[i]=Math.max(ends[i*2],ends[i*2+1])
      ordinals[i]=Math.min(ordinals[i*2],ordinals[i*2+1])
    }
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
