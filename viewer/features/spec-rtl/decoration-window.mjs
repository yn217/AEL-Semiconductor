import {createIntervalWindow,createIntervalWindowCooperatively} from '../../rendering/interval-window.mjs'
import {yieldToEventLoop} from '../../services/cooperative-yield.mjs'

// Immutable response decorations are indexed once, then queried per viewport.
export async function buildDecorationWindow(data,signal){
  const source=Array.isArray(data?.decorations)?data.decorations:[],rows=[],ranges=[]
  for(let i=0;i<source.length;i++){
    if(i&&i%4096===0){await yieldToEventLoop();signal?.throwIfAborted()}
    const range=source[i],span=range?.span
    if(!range||(range.version!=null&&range.version!==data.version))continue
    ranges.push(range)
    if(!span||!Number.isSafeInteger(span.startLine)||!Number.isSafeInteger(span.endLine)||span.endLine<span.startLine)continue
    rows.push({start:span.startLine,end:span.endLine-(span.endLine>span.startLine&&span.endColumn===1?1:0),ordinal:i,range})
  }
  signal?.throwIfAborted()
  const index=rows.length<2048?createIntervalWindow(rows):
    await createIntervalWindowCooperatively(rows,yieldToEventLoop,()=>signal?.aborted)
  return {ranges,query:(first,last)=>index.query(first,last).map(row=>row.range)}
}

// Anchor pages can contain many overlapping spans. Index once for viewport
// and folded-range queries rather than scanning the page on every repaint.
export async function buildAnchorWindow(anchors,signal){
  const rows=[]
  for(let i=0;i<anchors.length;i++){
    if(i&&i%4096===0){await yieldToEventLoop();signal?.throwIfAborted()}
    const anchor=anchors[i]
    if(Number.isSafeInteger(anchor?.startLine)&&Number.isSafeInteger(anchor.endLine)&&anchor.endLine>=anchor.startLine)
      rows.push({start:anchor.startLine,end:anchor.endLine,ordinal:i,anchor})
  }
  signal?.throwIfAborted()
  const index=rows.length<2048?createIntervalWindow(rows):
    await createIntervalWindowCooperatively(rows,yieldToEventLoop,()=>signal?.aborted)
  return {query:(first,last)=>index.query(first,last).map(row=>row.anchor)}
}
