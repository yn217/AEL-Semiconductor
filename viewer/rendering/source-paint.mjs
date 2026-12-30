import {sourceColumns} from '../features/spec-rtl/source-window.mjs'
import {visibleHighlights,packedHighlightSpans} from './span-index.js'

// Packed indexes are immutable snapshots. Reuse the decoded spans for repeated
// viewport paints without retaining source text or entire artifact revisions.
const paintRows=new WeakMap()
// A snapshot can retain many packed indexes. Bound decoded spans across all
// indexes as well as per index, so switching files cannot multiply the budget.
const paintLRU=new Map()
let paintSpanCount=0
function forgetPaint(entry){
  entry.rows.entries.delete(entry.key)
  entry.rows.count-=entry.value.length
  paintSpanCount-=entry.value.length
  paintLRU.delete(entry)
}

// Distribute active anchors once across the mounted rows. Preserve anchor
// order for overlapping ranges without rescanning every anchor on every row.
export function* sourceWindowSpans(active,first,count){
  const starts=Array.from({length:count},()=>[]),ends=Array.from({length:count+1},()=>[])
  const last=first+count-1
  let ordinal=0
  for(const anchor of active){
    const span=anchor?.snapshot?.span
    if(!anchor?.valid||!span||!Number.isSafeInteger(span.startLine)||
      !Number.isSafeInteger(span.endLine))continue
    const from=Math.max(first,span.startLine),to=Math.min(last,span.endLine)
    if(from>to)continue
    starts[from-first].push([ordinal,span]);ends[to-first+1].push(ordinal++)
  }
  const visible=new Map()
  let row=[]
  for(let i=0;i<count;i++){
    if(starts[i].length||ends[i].length){
      for(const id of ends[i])visible.delete(id)
      for(const [id,span] of starts[i])visible.set(id,span)
      row=[...visible].sort((a,b)=>a[0]-b[0]).map(entry=>entry[1])
    }
    yield row
  }
}
function cachedRows(index){
  let rows=paintRows.get(index)
  if(!rows){rows={entries:new Map(),count:0};paintRows.set(index,rows)}
  return rows
}
function rememberPaint(rows,key,spans){
  // Dense source lines are expensive to decode on every scroll. Retain them
  // within the same global span budget instead of excluding them entirely.
  if(!spans.length||spans.length>2048)return
  const value=Object.freeze(spans.map(span=>Object.freeze(span)))
  const entry={rows,key,value}
  rows.entries.set(key,entry);rows.count+=value.length
  paintLRU.set(entry,true);paintSpanCount+=value.length
  while(rows.entries.size>512||rows.count>16384){
    const oldest=rows.entries.keys().next().value
    forgetPaint(rows.entries.get(oldest))
  }
  while(paintLRU.size>2048||paintSpanCount>65536)forgetPaint(paintLRU.keys().next().value)
}

// Resolve columns only when this row has a potential painted span.
export function sourcePaintSpans(index,line,text){
  // UTF-16 length bounds the number of source columns. Most RTL rows have
  // no surrogate pairs, so this is already the exact query window.
  const limit=Math.min(text.length,4096)
  // Surrogate pairs need column conversion. Cache only the direct BMP case.
  const rows=index?.packed&&!/[\uD800-\uDBFF]/.test(text)?cachedRows(index):null
  const key=rows?line+':'+limit:null
  const cached=rows?.entries.get(key)
  if(cached){
    rows.entries.delete(key);rows.entries.set(key,cached)
    paintLRU.delete(cached);paintLRU.set(cached,true)
    return {spans:cached.value,columns:sourceColumns(text)}
  }
  const spansAt=columns=>index?.packed?packedHighlightSpans(index,line,columns):
    visibleHighlights(index,line,columns).map(anchor=>anchor.snapshot.span)
  let spans=spansAt(limit)
  if(!spans.length)return {spans:[],columns:null}
  const columns=sourceColumns(text)
  if(columns.length<limit)spans=spansAt(columns.length)
  if(rows){
    rememberPaint(rows,key,spans)
    return {spans:rows.entries.get(key)?.value||spans,columns}
  }
  return {spans,columns}
}

// Return a single paint interval when the primary range does not split it.
// Null requests the general event-based renderer.
export function singlePaintRange(span,line,length,primary){
  const start=Math.max(0,span.startLine===line?span.startColumn-1:0)
  const end=Math.min(length,span.endLine===line?span.endColumn-1:length)
  const p=primary&&primary.startLine<=line&&primary.endLine>=line
  const ps=p?Math.max(0,primary.startLine===line?primary.startColumn-1:0):0
  const pe=p?Math.min(length,primary.endLine===line?primary.endColumn-1:length):0
  const overlaps=pe>start&&ps<end
  if(end<=start||(overlaps&&(ps>start||pe<end)))return null
  return {start,end,primary:overlaps}
}

// Used only by opt-in measurements after the paint frames have elapsed.
export function hasVisibleSourcePaint(pane){
  const bounds=pane.getBoundingClientRect()
  if(!bounds.width||!bounds.height)return false
  for(const mark of pane.querySelectorAll('mark[data-trace-paint]')){
    for(const rect of mark.getClientRects()){
      if(rect.width&&rect.height&&rect.right>bounds.left&&rect.left<bounds.right&&
        rect.bottom>bounds.top&&rect.top<bounds.bottom)return true
    }
  }
  return false
}
