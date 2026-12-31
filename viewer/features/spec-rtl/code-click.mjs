// Click/follow decisions for the code viewer (docs/69 6.3). Pure functions:
// they never invent values that the supplied records do not contain.
const LEVELS=['L1','L2','L3']
const levelRank=level=>LEVELS.indexOf(level)
const compare=(a,b)=>a[0]-b[0]||a[1]-b[1]
const start=s=>[s.startLine,s.startColumn],end=s=>[s.endLine,s.endColumn]
const validSpan=s=>s&&Number.isInteger(s.startLine)&&Number.isInteger(s.startColumn)&&
  Number.isInteger(s.endLine)&&Number.isInteger(s.endColumn)&&s.startLine>=1&&s.startColumn>=1&&
  s.endColumn>=1&&compare(end(s),start(s))>0
const byStart=(a,b)=>compare(start(a.span),start(b.span))||
  String(a.id).localeCompare(String(b.id))

// Anchors from another revision are not decorated or offered as current.
export function currentAnchors(anchors,revision){
  return anchors.filter(a=>a.revision===revision&&validSpan(a.span))
}
export function staleAnchors(anchors,revision){
  return anchors.filter(a=>a.revision!==revision)
}

// Gutter marker: related candidates touching one logical line, in stable order.
export function gutterCandidates(anchors,line){
  return anchors.filter(a=>validSpan(a.span)&&a.span.startLine<=line&&
      (a.span.endLine>line||a.span.endLine===line&&a.span.endColumn>1)).sort(byStart)
}

// Explicit range selection: every anchor overlapping [start,end), end exclusive.
export function overlappingAnchors(anchors,sel){
  if(!validSpan(sel))return {ok:false,reason:'選択範囲が不正です。',anchors:[]}
  const hits=anchors.filter(a=>validSpan(a.span)&&
    compare(start(a.span),end(sel))<0&&compare(end(a.span),start(sel))>0).sort(byStart)
  return {ok:true,anchors:hits}
}

// Bound each request while allowing a selection to continue across windows.
export function candidateWindow(first,last,limit=192){
  if(!Number.isSafeInteger(first)||!Number.isSafeInteger(last)||first<1||last<first||
    !Number.isSafeInteger(limit)||limit<1)return null
  const size=Math.min(limit,last-first+1)
  return {size,nextFirst:first+size<=last?first+size:null}
}

// Ctrl+click: a definition target, or a reason why none is available.
export function definitionOutcome(result,{revision,artifact}={}){
  if(result==null)return {ok:false,reason:'一意に解決できる定義がありません。'}
  if(result.ambiguous||Array.isArray(result.candidates)&&result.candidates.length>1)
    return {ok:false,reason:'定義候補が複数あり未判定です。',candidates:result.candidates||[]}
  if(result.revision!==undefined&&revision!==undefined&&result.revision!==revision)
    return {ok:false,reason:'表示中の版と定義索引の版が一致しません。'}
  if(!validSpan(result.span))return {ok:false,reason:'定義の位置を原文上で解決できません。'}
  return {ok:true,target:{artifactId:result.artifactId||artifact,span:result.span,
    kind:result.kind||'definition',name:result.name}}
}

// Below L3 the elaborated instance/parameter values are removed, not guessed.
export function visibleFields(level,record){
  const out={...record}
  if(levelRank(level)<2){delete out.instanceValue;delete out.parameterValue}
  if(levelRank(level)<1)delete out.instancePath
  return out
}

// Same-named scopes are told apart by qualified name and instance path.
export function scopeLabels(scopes,level){
  return scopes.map(s=>{
    const qualified=s.qualifiedName||s.name
    const path=levelRank(level)>=1&&s.instancePath?s.instancePath:null
    return {id:s.id,qualifiedName:qualified,instancePath:path,
      label:path?qualified+' @ '+path:qualified+(levelRank(level)>=1?' @ 未判定':'')}
  })
}

// Macro definition/invocation/expansion are separate related entries.
export function macroRelated(macro){
  const entries=[]
  if(macro.definition)entries.push({role:'definition',label:'マクロ定義',span:macro.definition,
    artifactId:macro.definition.artifactId,editable:false})
  for(const call of macro.invocations||[])entries.push({role:'invocation',label:'マクロ呼出',
    span:call,artifactId:call.artifactId,editable:false})
  if(macro.expansion)entries.push({role:'expansion',label:'展開後（派生・読取専用）',
    text:macro.expansion.text,editable:false,derived:true,origin:macro.invocations?.[0]||null})
  return entries
}
export const isEditableSource=entry=>entry.role!=='expansion'&&entry.editable===true
