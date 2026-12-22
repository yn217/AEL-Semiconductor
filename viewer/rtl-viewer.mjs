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
    cache.set(n,entry)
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
    lineText:n=>line(n)?.text??null}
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
