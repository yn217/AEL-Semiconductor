import {yieldToEventLoop} from '../services/cooperative-yield.mjs'
// Paint spans are merged and ordered. Connectors need only the visible
// portions, and never require expansion of the entire packed buffer.
export function* paintAnchorsInWindow(index,artifact,window,limit=256){
  const p=index?.packed
  if(!p||!window)return
  let lo=0,hi=p.length/4
  while(lo<hi){
    const mid=(lo+hi)>>>1
    if(p[mid*4+2]<window.first||(p[mid*4+2]===window.first&&p[mid*4+3]===1))lo=mid+1
    else hi=mid
  }
  for(let i=lo*4,count=0;i<p.length&&p[i]<=window.last&&count<limit;i+=4,count++){
    yield {kind:'Anchor',valid:true,artifact,snapshot:{span:{
      startLine:p[i],startColumn:p[i+1],endLine:p[i+2],endColumn:p[i+3]}}}
  }
}

// File-local interval indexes for precise source highlighting.
// Memory is O(anchor count), independent of file length and span width.
export async function groupRangesByArtifact(ranges,yieldControl=yieldToEventLoop,signal=null){
  const groups=new Map()
  for(let first=0;first<ranges.length;first+=8192){
    signal?.throwIfAborted()
    const end=Math.min(ranges.length,first+8192)
    for(let i=first;i<end;i++){
      const range=ranges[i]
      let group=groups.get(range.artifact)
      if(!group){group=[];groups.set(range.artifact,group)}
      group.push(range)
    }
    if(end<ranges.length)await yieldControl()
  }
  signal?.throwIfAborted()
  return groups
}

// Share a grouping while panes need it. Superseded selections release their
// interest so an abandoned large grouping can stop at its next yield.
export function createArtifactGroups(group=groupRangesByArtifact){
  const cache=new WeakMap(), consumers=new Map()
  function release(pane,ticket){
    const use=consumers.get(pane)
    if(!use||(ticket!==undefined&&use.ticket!==ticket))return
    consumers.delete(pane);use.entry.users.delete(pane)
    if(!use.entry.done&&!use.entry.users.size){
      use.entry.controller.abort()
      if(cache.get(use.owner)===use.entry)cache.delete(use.owner)
    }
  }
  return {
    supersede(pane,owner){if(consumers.get(pane)?.owner!==owner)release(pane)},
    async read(pane,owner,ticket){
      if(consumers.get(pane)?.owner!==owner)release(pane)
      let entry=cache.get(owner)
      if(!entry){
        const controller=new AbortController()
        entry={controller,users:new Set(),done:false}
        entry.promise=group(owner,undefined,controller.signal).then(value=>{
          entry.done=true;return value
        },error=>{
          if(cache.get(owner)===entry)cache.delete(owner)
          throw error
        })
        cache.set(owner,entry)
      }
      entry.users.add(pane);consumers.set(pane,{owner,entry,ticket})
      try{return await entry.promise}finally{release(pane,ticket)}
    }
  }
}
// Packed paint indexes cross the worker boundary as a transferable buffer.
export function buildPackedHighlight(artifact,coordinates) {
  if(coordinates.length%4)throw Error('Invalid coordinates')
  const count=coordinates.length/4
  // The Core normally sends disjoint intervals in source order. Reuse the
  // transferred buffer when it already satisfies the merged-index contract.
  let ordered=true
  for(let i=4;i<coordinates.length;i+=4){
    if(coordinates[i]<coordinates[i-2]||
      (coordinates[i]===coordinates[i-2]&&coordinates[i+1]<=coordinates[i-1])){
      ordered=false
      break
    }
  }
  if(ordered)return {artifact,packed:coordinates}
  const order=new Uint32Array(count)
  for(let i=0;i<count;i++)order[i]=i*4
  order.sort((a,b)=>coordinates[a]-coordinates[b]||coordinates[a+1]-coordinates[b+1]||
    coordinates[a+2]-coordinates[b+2]||coordinates[a+3]-coordinates[b+3])
  const out=new Float64Array(coordinates.length)
  let used=0
  for(const i of order) {
    const last=used-4
    if(used&&(coordinates[i]<out[last+2]||
      (coordinates[i]===out[last+2]&&coordinates[i+1]<=out[last+3]))) {
      if(coordinates[i+2]>out[last+2]||
        (coordinates[i+2]===out[last+2]&&coordinates[i+3]>out[last+3])) {
        out[last+2]=coordinates[i+2];out[last+3]=coordinates[i+3]
      }
    } else {
      for(let j=0;j<4;j++)out[used++]=coordinates[i+j]
    }
  }
  return {artifact,packed:used===out.length?out:out.slice(0,used)}
}

// Packed spans are merged and sorted by position. Seek by the end position
// as well as the line so a narrow viewport in a dense line stays bounded.
function packedColumns(index,line,first,last,spansOnly=false) {
  const p=index.packed, count=p.length/4
  let lo=0,hi=count
  while(lo<hi){
    const mid=(lo+hi)>>>1, i=mid*4
    if(p[i+2]<line||(p[i+2]===line&&p[i+3]<=Math.max(1,first)))lo=mid+1
    else hi=mid
  }
  const result=[]
  for(let i=lo*4;i<p.length;i+=4){
    if(p[i]>line||(p[i]===line&&p[i+1]>=last))break
    const span={startLine:p[i],startColumn:p[i+1],endLine:p[i+2],endColumn:p[i+3]}
    result.push(spansOnly?span:{kind:'Anchor',valid:true,artifact:index.artifact,snapshot:{span}})
  }
  return result
}

// Paint needs coordinates only. Avoid allocating anchor and snapshot wrappers
// for every visible range in dense packed indexes.
export function packedHighlightSpans(index,line,columns){
  return index?.packed?packedColumns(index,line,0,columns+1,true):null
}

export function buildSpanIndexes(records){
  const grouped=new Map()
  for(const anchor of records){
    if(anchor.kind!=='Anchor'||!anchor.valid)continue
    if(!grouped.has(anchor.artifact))grouped.set(anchor.artifact,[])
    grouped.get(anchor.artifact).push(anchor)
  }
  const indexes=new Map()
  for(const [artifact,items] of grouped){
    items.sort((a,b)=>a.snapshot.span.startLine-b.snapshot.span.startLine||
      a.snapshot.span.endLine-b.snapshot.span.endLine)
    let base=1
    while(base<items.length)base*=2
    const compactLines=items.every(a=>a.snapshot.span.endLine<2147483647)
    const Lines=compactLines?Int32Array:Float64Array
    const maxEnd=new Lines(base*2)
    const minEnd=new Lines(base*2)
    minEnd.fill(compactLines?2147483647:Infinity)
    const ends=new Lines(items.length)
    for(let i=0;i<items.length;i++){
      const span=items[i].snapshot.span
      const last=span.endLine-Number(span.endLine>span.startLine&&span.endColumn===1)
      ends[i]=minEnd[base+i]=maxEnd[base+i]=last
    }
    ends.sort()
    for(let i=base-1;i;i--){
      maxEnd[i]=Math.max(maxEnd[i*2],maxEnd[i*2+1])
      minEnd[i]=Math.min(minEnd[i*2],minEnd[i*2+1])
    }
    indexes.set(artifact,{items,base,maxEnd,minEnd,ends})
  }
  return indexes
}

export function anchorsAt(index,line){
  return anchorsPageAt(index,line,0,Infinity).items
}

// Visit only intervals intersecting a half-open source selection.
export function* anchorsInSelection(index,first,column,last,endColumn){
  if(!index||first>last||first===last&&column>=endColumn)return
  const before=(line,col,otherLine,otherCol)=>line<otherLine||line===otherLine&&col<otherCol
  let lo=0,hi=index.items.length
  while(lo<hi){
    const mid=(lo+hi)>>>1
    if(index.items[mid].snapshot.span.startLine<=last)lo=mid+1
    else hi=mid
  }
  function* visit(node,left,right){
    if(left>=lo||index.maxEnd[node]<first)return
    if(right-left===1){
      const anchor=index.items[left], s=anchor?.snapshot.span
      if(s&&before(s.startLine,s.startColumn,last,endColumn)&&before(first,column,s.endLine,s.endColumn))yield anchor
      return
    }
    const mid=(left+right)>>>1
    yield* visit(node*2,left,mid)
    yield* visit(node*2+1,mid,right)
  }
  yield* visit(1,0,index.base)
}

// Count fully covered subtrees without visiting each anchor. Only boundary
// nodes need exact column checks; deep pages can skip whole matching subtrees.
const selectionColumns=new WeakMap()
function columnBounds(index){
  let bounds=selectionColumns.get(index)
  if(bounds)return bounds
  // Dense generated source can have millions of anchors. Use 32-bit arrays
  // for ordinary coordinates and retain exact floating-point integers for
  // exceptional large positions. Reserve the maximum value for empty nodes.
  const fits=v=>Number.isSafeInteger(v)&&v>=0&&v<0xffffffff
  const compact=index.items.every(a=>{
    const s=a.snapshot.span
    return fits(s.startColumn)&&fits(s.endColumn)&&fits(s.endLine)
  })
  const Numbers=compact?Uint32Array:Float64Array
  const n=index.base*2, minStart=new Numbers(n), maxStart=new Numbers(n),
    minEnd=new Numbers(n), maxEnd=new Numbers(n), actualEndLine=new Numbers(n)
  const empty=compact?0xffffffff:Infinity
  minStart.fill(empty);minEnd.fill(empty)
  for(let i=0;i<index.items.length;i++){
    const s=index.items[i].snapshot.span, node=index.base+i
    minStart[node]=maxStart[node]=s.startColumn
    minEnd[node]=maxEnd[node]=s.endColumn
    actualEndLine[node]=s.endLine
  }
  for(let node=index.base-1;node;node--){
    minStart[node]=Math.min(minStart[node*2],minStart[node*2+1])
    maxStart[node]=Math.max(maxStart[node*2],maxStart[node*2+1])
    minEnd[node]=Math.min(minEnd[node*2],minEnd[node*2+1])
    maxEnd[node]=Math.max(maxEnd[node*2],maxEnd[node*2+1])
    actualEndLine[node]=Math.max(actualEndLine[node*2],actualEndLine[node*2+1])
  }
  bounds={minStart,maxStart,minEnd,maxEnd,actualEndLine}
  selectionColumns.set(index,bounds)
  return bounds
}
export function selectionAnchorPage(index,first,column,last,endColumn,start=0,size=20){
  const items=[]
  if(!index||!Number.isInteger(start)||start<0||!Number.isInteger(size)||size<0||
    first>last||first===last&&column>=endColumn)return {items,total:0}
  const before=(line,col,otherLine,otherCol)=>line<otherLine||line===otherLine&&col<otherCol
  function lowerLine(line){
    let lo=0,hi=index.items.length
    while(lo<hi){
      const mid=(lo+hi)>>>1
      if(index.items[mid].snapshot.span.startLine<line)lo=mid+1
      else hi=mid
    }
    return lo
  }
  const fullStart=lowerLine(last), afterLast=lowerLine(last+1)
  // Dense single-line selections otherwise visit every anchor, even for a
  // deep page. Build column bounds only for large single-line queries.
  const columns=first===last&&afterLast-fullStart>128?columnBounds(index):null
  let total=0
  function visit(node,left,right){
    if(left>=afterLast||index.maxEnd[node]<first)return
    if(columns){
      const startLine=index.items[left].snapshot.span.startLine
      if(startLine===first&&columns.minStart[node]>=endColumn)return
      if(columns.actualEndLine[node]===first&&columns.maxEnd[node]<=column)return
    }
    const coveredColumns=columns&&right<=afterLast&&left>=fullStart&&
      columns.maxStart[node]<endColumn&&
      (index.minEnd[node]>first||index.minEnd[node]===first&&columns.minEnd[node]>column)
    if((right<=fullStart&&index.minEnd[node]>first)||coveredColumns){
      const count=right-left, offset=Math.max(0,start-total)
      const take=Math.min(count-offset,size-items.length)
      if(take>0)for(let i=left+offset;i<left+offset+take;i++)items.push(index.items[i])
      total+=count
      return
    }
    if(right-left===1){
      const anchor=index.items[left], s=anchor?.snapshot.span
      if(s&&before(s.startLine,s.startColumn,last,endColumn)&&before(first,column,s.endLine,s.endColumn)){
        if(total>=start&&items.length<size)items.push(anchor)
        total++
      }
      return
    }
    const mid=(left+right)>>>1
    visit(node*2,left,mid);visit(node*2+1,mid,right)
  }
  visit(1,0,index.base)
  return {items,total}
}

// Highlighting needs the union of spans, whereas link navigation needs every
// anchor. Keep those indexes separate so dense overlaps cost one paint range.
export function buildHighlightIndex(artifact,anchors){
  const spans=anchors.map(a=>a.snapshot.span).sort((a,b)=>
    a.startLine-b.startLine||a.startColumn-b.startColumn||a.endLine-b.endLine||a.endColumn-b.endColumn)
  const merged=[]
  for(const span of spans){
    const last=merged[merged.length-1]
    if(last&&(span.startLine<last.endLine||
      (span.startLine===last.endLine&&span.startColumn<=last.endColumn))){
      if(span.endLine>last.endLine||(span.endLine===last.endLine&&span.endColumn>last.endColumn)){
        last.endLine=span.endLine;last.endColumn=span.endColumn
      }
    }else merged.push({...span})
  }
  const items=merged.map(span=>({kind:'Anchor',valid:true,artifact,snapshot:{span}}))
  const index=buildSpanIndexes(items).get(artifact)
  if(index){
    const single=new Map(), multi=[]
    for(const item of items){
      const span=item.snapshot.span
      if(span.startLine!==span.endLine){multi.push(item);continue}
      if(!single.has(span.startLine))single.set(span.startLine,[])
      single.get(span.startLine).push(item)
    }
    index.visibleSingle=single
    index.visibleMulti=buildSpanIndexes(multi).get(artifact)
  }
  return index
}

export function visibleHighlights(index,line,columns){
  if(!index)return []
  if(index.packed)return packedColumns(index,line,0,columns+1)
  if(!index.visibleSingle)return anchorsAt(index,line)
  const items=anchorsAt(index.visibleMulti,line)
  const single=index.visibleSingle.get(line)||[]
  for(const item of single){
    if(item.snapshot.span.startColumn>columns)break
    items.push(item)
  }
  return items
}

// Return only lines touched by this paint index inside the mounted window.
// The tree prunes unrelated spans; packed indexes are already merged in order.
export function highlightLinesInWindow(index,first,last){
  const lines=new Set()
  if(!index||last<first)return lines
  function add(start,end){
    for(let line=Math.max(first,start);line<=Math.min(last,end);line++)lines.add(line)
  }
  if(index.packed){
    const p=index.packed
    let lo=0,hi=p.length/4
    while(lo<hi){
      const mid=(lo+hi)>>>1
      if(p[mid*4+2]<first)lo=mid+1
      else hi=mid
    }
    for(let i=lo*4;i<p.length&&p[i]<=last;){
      const line=p[i]
      add(line,p[i+2]-Number(p[i+2]>line&&p[i+3]===1))
      i+=4
      if(i<p.length&&p[i]===line){
        // Merged intervals are disjoint. Only the final interval starting
        // on this line can extend to a later line.
        let left=i/4,right=p.length/4
        while(left<right){
          const mid=Math.floor((left+right)/2)
          if(p[mid*4]<=line)left=mid+1
          else right=mid
        }
        i=(left-1)*4
        add(line,p[i+2]-Number(p[i+2]>line&&p[i+3]===1))
        i+=4
      }
    }
  }else if(index.visibleSingle){
    // Highlight indexes contain sorted, disjoint spans. Only the last span
    // starting on a line can extend beyond it, even for a dense source line.
    const items=index.items
    let lo=0,hi=items.length
    while(lo<hi){
      const mid=(lo+hi)>>>1
      if(items[mid].snapshot.span.endLine<first)lo=mid+1
      else hi=mid
    }
    for(let i=lo;i<items.length;){
      const line=items[i].snapshot.span.startLine
      if(line>last)break
      let left=i+1
      if(left<items.length&&items[left].snapshot.span.startLine===line){
        let right=items.length
        while(left<right){
          const mid=(left+right)>>>1
          if(items[mid].snapshot.span.startLine<=line)left=mid+1
          else right=mid
        }
      }
      const span=items[left-1].snapshot.span
      add(line,span.endLine-Number(span.endLine>line&&span.endColumn===1))
      i=left
    }
  }else{
    let lo=0,hi=index.items.length
    while(lo<hi){
      const mid=(lo+hi)>>>1
      if(index.items[mid].snapshot.span.startLine<=last)lo=mid+1
      else hi=mid
    }
    function visit(node,left,right){
      if(left>=lo||index.maxEnd[node]<first)return
      if(right-left===1){
        const span=index.items[left].snapshot.span
        add(span.startLine,span.endLine-Number(span.endLine>span.startLine&&span.endColumn===1))
        return
      }
      const mid=(left+right)>>>1
      visit(node*2,left,mid);visit(node*2+1,mid,right)
    }
    visit(1,0,index.base)
  }
  return lines
}

export function columnHighlights(index,line,first,last){
  if(!index)return []
  if(index.packed)return packedColumns(index,line,first,last)
  if(!index.visibleSingle)return anchorsAt(index,line).filter(a=>{
    const s=a.snapshot.span
    return (s.startLine<line||s.startColumn<last)&&(s.endLine>line||s.endColumn>first)
  })
  const items=anchorsAt(index.visibleMulti,line).filter(a=>{
    const s=a.snapshot.span
    return (s.startLine<line||s.startColumn<last)&&(s.endLine>line||s.endColumn>first)
  })
  const single=index.visibleSingle.get(line)||[]
  let lo=0,hi=single.length
  while(lo<hi){
    const mid=(lo+hi)>>>1
    if(single[mid].snapshot.span.endColumn<=first)lo=mid+1
    else hi=mid
  }
  for(let i=lo;i<single.length&&single[i].snapshot.span.startColumn<last;i++)items.push(single[i])
  return items
}

// Find the next span starting on this line without materializing every
// off-screen span in a long source row. Highlight indexes contain sorted,
// merged intervals in both packed and object form.
export function nextHighlightOnLine(index,line,column){
  if(!index)return null
  const packed=index.packed, count=packed?packed.length/4:index.items.length
  const spanAt=i=>packed?{startLine:packed[i*4],startColumn:packed[i*4+1],
    endLine:packed[i*4+2],endColumn:packed[i*4+3]}:index.items[i].snapshot.span
  let lo=0,hi=count
  while(lo<hi){
    const mid=Math.floor((lo+hi)/2)
    const span=spanAt(mid)
    if(span.startLine<line||(span.startLine===line&&span.startColumn<=column))lo=mid+1
    else hi=mid
  }
  if(lo===count)return null
  const span=spanAt(lo)
  return span.startLine===line?span:null
}

// A span may cross the preview boundary. In that case open the first
// unrendered column rather than jumping to a later span or the file start.
export function nextHighlightColumn(index,line,visible){
  if(columnHighlights(index,line,visible+1,visible+2).length)return visible+1
  return nextHighlightOnLine(index,line,visible)?.startColumn||null
}

export function hasAnchorAt(index,line){
  if(!index)return false
  let lo=0,hi=index.items.length
  while(lo<hi){
    const mid=(lo+hi)>>>1
    if(index.items[mid].snapshot.span.startLine<=line)lo=mid+1
    else hi=mid
  }
  const visit=(node,left,right)=>{
    if(left>=lo||index.maxEnd[node]<line)return false
    if(right-left===1){
      if(left<index.items.length&&index.items[left].snapshot.span.endLine>=line)
        return true
      return false
    }
    const mid=(left+right)>>>1
    return visit(node*2,left,mid)||(mid<lo&&visit(node*2+1,mid,right))
  }
  return visit(1,0,index.base)
}

export function anchorsPageAt(index,line,start=0,size=64){
  if(!index||!Number.isInteger(start)||start<0||!(size===Infinity||(Number.isInteger(size)&&size>=0)))
    return {items:[],total:0}
  let lo=0,hi=index.items.length
  while(lo<hi){
    const mid=(lo+hi)>>>1
    if(index.items[mid].snapshot.span.startLine<=line)lo=mid+1
    else hi=mid
  }
  // All expired intervals necessarily started before this line. Count them
  // independently so even a one-item page never enumerates every overlap.
  let expired=0,upper=index.ends.length
  while(expired<upper){
    const mid=(expired+upper)>>>1
    if(index.ends[mid]<line)expired=mid+1
    else upper=mid
  }
  const total=lo-expired, items=[]
  let skip=start
  if(skip>=total||size===0)return {items,total}
  const visit=(node,left,right)=>{
    if(left>=lo||items.length>=size||index.maxEnd[node]<line)return
    // Dense subtrees can be skipped in one step during deep pagination.
    if(index.minEnd[node]>=line){
      const count=Math.min(right,lo)-left
      if(skip>=count){skip-=count;return}
      const from=left+skip, end=Math.min(left+count,from+size-items.length)
      for(let i=from;i<end;i++)items.push(index.items[i])
      skip=0
      return
    }
    if(right-left===1){
      if(left<index.items.length&&index.items[left].snapshot.span.endLine>=line){
        if(skip)skip--
        else items.push(index.items[left])
      }
      return
    }
    const mid=(left+right)>>>1
    visit(node*2,left,mid)
    if(mid<lo)visit(node*2+1,mid,right)
  }
  visit(1,0,index.base)
  return {items,total}
}
