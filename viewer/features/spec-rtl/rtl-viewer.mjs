// Pure view-models for the shared RTL/UVM/SVA code viewer (docs/69 §6.1). No DOM, no fetch.
const KINDS=new Set(['RTL','UVM','SVA'])
const LEVELS=new Set(['L1','L2','L3'])
const STATES=new Set(['loading','ready','partial','error','stale'])
const known=(v,ok)=>typeof v==='string'&&v!==''&&(!ok||ok.has(v))?v:null

// Unspecified or unrecognised values stay null (unknown); nothing is guessed.
export function codeToolbarModel(ctx={}){
  const level=known(ctx.level,LEVELS)
  return {
    kind:known(ctx.kind,KINDS),
    file:known(ctx.file),
    version:known(ctx.version),
    profile:known(ctx.profile),
    scope:known(ctx.scope),
    level,
    state:STATES.has(ctx.state)?ctx.state:'unknown',
    // Only L3 may show instance/parameter-resolved values.
    instanceValuesAllowed:level==='L3'
  }
}

// Positions are 1-based line/column; anchors are the ordered anchor list for the file.
export function sourceLocationBarModel(cursor,anchors=[],selectedId=null){
  const ok=cursor&&Number.isSafeInteger(cursor.line)&&cursor.line>=1&&Number.isSafeInteger(cursor.column)&&cursor.column>=1
  const index=selectedId==null?-1:anchors.findIndex(a=>a.id===selectedId)
  return {
    line:ok?cursor.line:null,
    column:ok?cursor.column:null,
    anchorIndex:index>=0?index+1:null,
    anchorCount:anchors.length,
    label:(ok?cursor.line+':'+cursor.column:'?:?')+' / '+(index>=0?(index+1)+'/'+anchors.length:'-/'+anchors.length)
  }
}

export function stepAnchor(anchors,selectedId,dir){
  if(!anchors.length||(dir!==1&&dir!==-1))return null
  const i=anchors.findIndex(a=>a.id===selectedId)
  if(i<0)return anchors[dir===1?0:anchors.length-1].id
  return anchors[(i+dir+anchors.length)%anchors.length].id
}

// One gutter entry per logical line: count, aggregated state and the roles present.
export function traceGutterModel(anchors=[],line){
  const here=anchors.filter(a=>a.startLine<=line&&line<=(a.endLine??a.startLine))
  const states=[...new Set(here.map(a=>a.state||'unknown'))].sort()
  const roles=[...new Set(here.map(a=>a.role||'unknown'))].sort()
  return {line,count:here.length,state:states.length===0?null:states.length===1?states[0]:'mixed',roles,ids:here.map(a=>a.id)}
}

// Definition/reference popup. Unresolvable symbols return a reason, never a guessed target.
export function symbolPopupModel(symbol,ctx={}){
  if(!symbol||typeof symbol.name!=='string'||!symbol.name)return {status:'unresolved',reason:'symbol-missing',definitions:[],references:[]}
  const defs=symbol.definitions||[], refs=symbol.references||[]
  const qualified=defs.length===1?defs[0].qualifiedName||null:null
  const status=defs.length===0?'unresolved':defs.length>1?'ambiguous':'resolved'
  return {
    status,
    reason:status==='unresolved'?'no-definition':status==='ambiguous'?'multiple-scopes':null,
    name:symbol.name,
    qualifiedName:qualified,
    instancePath:ctx.level==='L3'&&defs.length===1?defs[0].instancePath||null:null,
    definitions:defs.map(d=>({qualifiedName:d.qualifiedName||null,instancePath:ctx.level==='L3'?d.instancePath||null:null,span:d.span||null})),
    references:refs
  }
}

// Focus-mode ranges must stay references into the original file.
export function focusRange(file,span,totalLines){
  const ok=span&&Number.isSafeInteger(span.startLine)&&Number.isSafeInteger(span.endLine)&&
    span.startLine>=1&&span.endLine>=span.startLine&&Number.isSafeInteger(totalLines)&&span.endLine<=totalLines
  return ok?{file,startLine:span.startLine,endLine:span.endLine,editable:false}:{file,diagnostic:'invalid-range',editable:false}
}

// Source coordinate and decoration contract of docs/69 6.2 (pure functions).
// Spans: byte offsets from file start (BOM included), 1-based code point
// line/column, end exclusive. Only "\n" and "\r\n" end a line; a lone "\r" is
// ordinary text. The BOM is not a column; offsets inside it, inside a UTF-8
// sequence, or between CR and LF are diagnostics, never rounded.
const decoder=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true})

function diagnostic(code,message){return {ok:false,diagnostic:{code,message}}}

export function createSourceMap(bytes){
  let bomLength=0
  if(bytes.length>=3&&bytes[0]===0xef&&bytes[1]===0xbb&&bytes[2]===0xbf)bomLength=3
  const starts=[bomLength], ends=[]
  for(let i=bomLength;i<bytes.length;i++){
    if(bytes[i]===0x0a){
      ends.push(i>starts[starts.length-1]&&bytes[i-1]===0x0d?i-1:i)
      starts.push(i+1)
    }
  }
  ends.push(bytes.length)
  const cache=new Map()
  function line(n){
    if(cache.has(n))return cache.get(n)
    let text
    try{text=decoder.decode(bytes.subarray(starts[n-1],ends[n-1]))}catch{cache.set(n,null);return null}
    const byteAt=[0], u16At=[0]
    let b=0,u=0
    for(const ch of text){
      const cp=ch.codePointAt(0)
      b+=cp<0x80?1:cp<0x800?2:cp<0x10000?3:4
      u+=ch.length
      byteAt.push(b);u16At.push(u)
    }
    const entry={text,byteAt,u16At}
    // Keep coordinate tables bounded even when navigating very large files.
    if(text.length<=4096){
      cache.set(n,entry)
      if(cache.size>256)cache.delete(cache.keys().next().value)
    }
    return entry
  }
  function lineOfByte(offset){
    let lo=0,hi=starts.length-1
    while(lo<hi){const mid=(lo+hi+1)>>>1;if(starts[mid]<=offset)lo=mid;else hi=mid-1}
    return lo+1
  }
  function positionOfByte(offset){
    if(!Number.isSafeInteger(offset)||offset<0||offset>bytes.length)
      return diagnostic('offset-out-of-range','byte offset '+offset+' is outside the file')
    if(offset<bomLength)return diagnostic('offset-inside-bom','byte offset '+offset+' is inside the BOM')
    const n=lineOfByte(offset), entry=line(n)
    if(!entry)return diagnostic('invalid-utf8','line '+n+' is not valid UTF-8')
    if(offset>ends[n-1])return diagnostic('offset-inside-terminator','byte offset '+offset+' is inside a line terminator')
    const rel=offset-starts[n-1]
    let lo=0,hi=entry.byteAt.length-1
    while(lo<hi){const mid=(lo+hi)>>>1;if(entry.byteAt[mid]<rel)lo=mid+1;else hi=mid}
    if(entry.byteAt[lo]!==rel)return diagnostic('offset-inside-character','byte offset '+offset+' is inside a UTF-8 sequence')
    return {ok:true,line:n,column:lo+1}
  }
  function byteOfPosition(n,column){
    if(!Number.isSafeInteger(n)||!Number.isSafeInteger(column)||n<1||column<1||n>starts.length)
      return diagnostic('position-out-of-range','line '+n+' column '+column+' does not exist')
    const entry=line(n)
    if(!entry)return diagnostic('invalid-utf8','line '+n+' is not valid UTF-8')
    if(column>entry.byteAt.length)
      return diagnostic('position-out-of-range','line '+n+' column '+column+' is past the line end')
    return {ok:true,byte:starts[n-1]+entry.byteAt[column-1]}
  }
  function utf16Column(n,column){
    const entry=Number.isSafeInteger(n)&&n>=1&&n<=starts.length?line(n):null
    if(!entry||!Number.isSafeInteger(column)||column<1||column>entry.u16At.length)return null
    return entry.u16At[column-1]+1
  }
  return {byteLength:bytes.length,lineCount:starts.length,bomLength,positionOfByte,byteOfPosition,utf16Column,
    lineText:n=>Number.isSafeInteger(n)&&n>=1&&n<=starts.length?line(n)?.text??null:null}
}

// Resolve a span given as bytes ({startByte,endByte}) or as code point
// coordinates. Invalid input yields a diagnostic and no position.
export function resolveSpan(map,span){
  if(!span)return diagnostic('span-missing','span is absent')
  let sl,sc,el,ec,sb,eb
  if('startByte' in span){
    sb=span.startByte;eb=span.endByte
    const a=map.positionOfByte(sb);if(!a.ok)return a
    const b=map.positionOfByte(eb);if(!b.ok)return b
    ;({line:sl,column:sc}=a);({line:el,column:ec}=b)
  }else{
    ({startLine:sl,startColumn:sc,endLine:el,endColumn:ec}=span)
    const a=map.byteOfPosition(sl,sc);if(!a.ok)return a
    const b=map.byteOfPosition(el,ec);if(!b.ok)return b
    sb=a.byte;eb=b.byte
  }
  if(eb<=sb)return diagnostic('span-empty-or-reversed','end must be after start (end exclusive)')
  return {ok:true,startByte:sb,endByte:eb,startLine:sl,startColumn:sc,endLine:el,endColumn:ec,
    startUtf16:map.utf16Column(sl,sc)-1,endUtf16:map.utf16Column(el,ec)-1}
}

// Layers stay separate. A line's `primary` flag wins display; secondary and
// search are not ranked against each other (the specification gives no order).
export const decorationLayers=['primary','secondary','search']
// Index only the requested viewport. A decoration ending at column 1 does
// not cover its final line. Preserve input order for overlapping layers.
export function indexDecorations(ranges,first,last){
  const byLine=new Map()
  if(!Number.isSafeInteger(first)||!Number.isSafeInteger(last)||last<first)return byLine
  for(const range of ranges){
    const s=range?.span
    if(!decorationLayers.includes(range?.layer)||!s||!Number.isSafeInteger(s.startLine)||
      !Number.isSafeInteger(s.endLine)||s.endLine<s.startLine)continue
    const end=s.endLine-(s.endLine>s.startLine&&s.endColumn===1?1:0)
    for(let n=Math.max(first,s.startLine);n<=Math.min(last,end);n++){
      if(!byLine.has(n))byLine.set(n,[])
      byLine.get(n).push(range)
    }
  }
  return byLine
}
export function decorateLines(ranges,first,last){
  const lines=new Map()
  for(const range of ranges){
    if(!decorationLayers.includes(range.layer))continue
    const s=range.span
    if(!s||!(s.endLine>=s.startLine))continue
    for(let n=Math.max(first,s.startLine);n<=Math.min(last,s.endLine);n++){
      if(n===s.endLine&&s.endColumn===1&&s.endLine>s.startLine)continue
      let entry=lines.get(n)
      if(!entry){entry={line:n,primary:false,gutter:0,layers:{primary:[],secondary:[],search:[]}};lines.set(n,entry)}
      entry.layers[range.layer].push(range.id)
      entry.gutter++
      if(range.layer==='primary')entry.primary=true
    }
  }
  return lines
}

// 1-based code point column -> 0-based UTF-16 index of one line's text; null when past the line end.
export function utf16Index(text,column){
  if(typeof text!=='string'||!Number.isSafeInteger(column)||column<1)return null
  let u=0
  for(const ch of text){if(--column===0)return u;u+=ch.length}
  return column===1?u:null
}

// Resolve all requested code-point columns in a single pass through a line.
export function utf16Columns(text,columns){
  const wanted=[...new Set(columns.filter(c=>Number.isSafeInteger(c)&&c>=1))].sort((a,b)=>a-b)
  const out=new Map();let column=1,index=0,next=0
  for(const ch of text){
    if(next<wanted.length&&wanted[next]===column)out.set(wanted[next++],index)
    if(next===wanted.length)return out
    index+=ch.length;column++
  }
  if(next<wanted.length&&wanted[next]===column)out.set(wanted[next],index)
  return out
}

// Split one line into segments carrying the layers that cover them. Ranges
// whose columns do not exist in the line are returned as diagnostics, never
// clamped. Segment `top` is 'primary' when present; otherwise it stays null
// because secondary/search have no specified order.
export function lineSegments(text,line,ranges){
  const relevant=ranges.filter(r=>decorationLayers.includes(r.layer)&&r.span&&r.span.startLine<=line&&line<=r.span.endLine)
  const columns=utf16Columns(text,relevant.flatMap(r=>[
    ...(r.span.startLine===line?[r.span.startColumn]:[]),...(r.span.endLine===line?[r.span.endColumn]:[])]))
  const cuts=new Set([0,text.length]), spans=[], diagnostics=[]
  for(const r of relevant){
    if(!decorationLayers.includes(r.layer)||!r.span||!(r.span.endLine>=r.span.startLine))continue
    const s=r.span
    if(line<s.startLine||line>s.endLine)continue
    if(line===s.endLine&&s.endColumn===1&&s.endLine>s.startLine)continue
    const a=line===s.startLine?columns.get(s.startColumn)??null:0
    const b=line===s.endLine?columns.get(s.endColumn)??null:text.length
    if(a==null||b==null||b<a){diagnostics.push({id:r.id,code:'range-invalid'});continue}
    if(b===a)continue
    spans.push({id:r.id,layer:r.layer,a,b,order:spans.length});cuts.add(a);cuts.add(b)
  }
  const points=[...cuts].sort((x,y)=>x-y), segments=[]
  const starts=new Map(),ends=new Map(),active=new Set()
  for(const span of spans){
    if(!starts.has(span.a))starts.set(span.a,[])
    if(!ends.has(span.b))ends.set(span.b,[])
    starts.get(span.a).push(span);ends.get(span.b).push(span)
  }
  for(let i=0;i<points.length-1;i++){
    const [start,end]=[points[i],points[i+1]]
    for(const span of ends.get(start)||[])active.delete(span)
    for(const span of starts.get(start)||[])active.add(span)
    const covering=[...active].sort((a,b)=>a.order-b.order)
    const layers=decorationLayers.filter(l=>covering.some(s=>s.layer===l))
    segments.push({text:text.slice(start,end),layers,ids:covering.map(s=>s.id),top:layers.includes('primary')?'primary':null})
  }
  return {segments,diagnostics}
}

// folds: [{start,end}] hide lines start+1..end. Only folds containing the
// target are expanded; a target already in the viewport does not scroll.
export function revealLine(folds,line,viewport){
  const expand=folds.filter(f=>f.start<line&&line<=f.end)
  const visible=!!viewport&&line>=viewport.first&&line<=viewport.last
  return {expand,scroll:!visible}
}

// An invalid span reports its diagnostic and moves nothing.
export function revealSpan(map,span,folds,viewport){
  const r=resolveSpan(map,span)
  if(!r.ok)return {ok:false,diagnostic:r.diagnostic,expand:[],scroll:false}
  return {ok:true,...revealLine(folds,r.startLine,viewport)}
}
