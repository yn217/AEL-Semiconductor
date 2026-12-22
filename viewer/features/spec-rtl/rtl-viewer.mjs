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
