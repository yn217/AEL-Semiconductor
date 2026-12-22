// docs/23 §2 design tokens and docs/78 §6.3 visibility rules.
export const TOKENS={
  light:{'surface.canvas':'#FFFFFF','surface.chrome':'#F4F6F8','surface.raised':'#EDF1F5','text.primary':'#202833','text.secondary':'#526170','line.border':'#D4DAE1','accent.trace':'#245C9C','status.pass':'#237649','status.warning':'#8D5800','status.fail':'#B32637','status.unknown':'#586474'},
  dark:{'surface.canvas':'#1C2027','surface.chrome':'#161A20','surface.raised':'#262C35','text.primary':'#E4E8ED','text.secondary':'#A9B4C3','line.border':'#39414C','accent.trace':'#80B5FF','status.pass':'#70C994','status.warning':'#E6B65B','status.fail':'#F18D98','status.unknown':'#A9B4C3'}
}
export const TEXT_RATIO=4.5, NON_TEXT_RATIO=3

function channel(v){v/=255;return v<=0.03928?v/12.92:((v+0.055)/1.055)**2.4}
export function luminance(hex){
  const m=/^#([0-9a-f]{6})$/i.exec(hex)
  if(!m)return null
  const n=parseInt(m[1],16)
  return 0.2126*channel(n>>16)+0.7152*channel((n>>8)&255)+0.0722*channel(n&255)
}
export function contrastRatio(a,b){
  const la=luminance(a), lb=luminance(b)
  if(la===null||lb===null)return null
  return (Math.max(la,lb)+0.05)/(Math.min(la,lb)+0.05)
}

// Color is never the only cue: every state carries a symbol and a text label.
export const STATE_MARKERS={
  trace:{token:'accent.trace',symbol:'↔',label:'trace'},
  review:{token:'status.warning',symbol:'⚠',label:'要確認'},
  fail:{token:'status.fail',symbol:'✖',label:'FAIL'},
  pass:{token:'status.pass',symbol:'✔',label:'PASS'},
  unknown:{token:'status.unknown',symbol:'?',label:'未判定'}
}
export function stateMarker(state){
  return Object.hasOwn(STATE_MARKERS,state)?STATE_MARKERS[state]:STATE_MARKERS.unknown
}

// primary/secondary/search differ by number marker and line style, not color only.
export const RANGE_MARKERS={
  primary:{numbered:true,emphasis:'strong',underline:'solid',border:'solid'},
  secondary:{numbered:true,emphasis:'subtle',underline:'none',border:'dashed'},
  search:{numbered:false,emphasis:'none',underline:'dotted',border:'none'}
}
export function rangeMarker(role,index){
  if(!Object.hasOwn(RANGE_MARKERS,role))return null
  const m=RANGE_MARKERS[role]
  return {role,...m,number:m.numbered&&Number.isInteger(index)&&index>0?index:null}
}

const FORBIDDEN_DECORATION=/text-shadow|animation\s*:|@keyframes|drop-shadow|gradient\s*\(|box-shadow\s*:[^;}]*\b0(?:px)?\s+0(?:px)?\s+[1-9]/i
export function findForbiddenDecoration(css){
  return FORBIDDEN_DECORATION.test(css)
}

export function measureTokens(tokens=TOKENS){
  const rows=[]
  for(const [theme,t] of Object.entries(tokens)){
    for(const fg of ['text.primary','text.secondary','accent.trace','status.pass','status.warning','status.fail','status.unknown'])
      for(const bg of ['surface.canvas','surface.chrome','surface.raised'])
        rows.push({theme,fg,bg,kind:'text',target:TEXT_RATIO,ratio:contrastRatio(t[fg],t[bg])})
    for(const fg of ['accent.trace','line.border'])
      rows.push({theme,fg,bg:'surface.canvas',kind:'non-text',target:NON_TEXT_RATIO,ratio:contrastRatio(t[fg],t['surface.canvas'])})
  }
  return rows.map(r=>({...r,pass:r.ratio!==null&&r.ratio>=r.target}))
}
