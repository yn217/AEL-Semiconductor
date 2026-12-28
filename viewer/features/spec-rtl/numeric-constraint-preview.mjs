// Integer bounds are calculated exactly. Units are compared literally and are
// never converted. The width limit bounds the cost of the preview only.
export function numericConstraintPreview({width,signedness,unit,boundsUnit,min,max}){
  const errors=[], notes=[]
  const w=String(width??'').trim(), lo=String(min??'').trim(), hi=String(max??'').trim()
  const u=String(unit??'').trim(), bu=String(boundsUnit??'').trim()
  if(!/^\d{1,4}$/.test(w)||Number(w)<1||Number(w)>4096)errors.push('幅は 1〜4096 bit の整数で指定してください。')
  if(!['signed','unsigned'].includes(signedness))errors.push('符号付き・符号なしを指定してください。')
  const integer=s=>/^[+-]?\d{1,1234}$/.test(s)
  if(lo&&!integer(lo)||hi&&!integer(hi))errors.push('上下限は十進整数で指定してください。丸めは行いません。')
  let range=null
  if(!errors.length){
    const bits=BigInt(w)
    const lower=signedness==='signed'?-(1n<<(bits-1n)):0n
    const upper=signedness==='signed'?(1n<<(bits-1n))-1n:(1n<<bits)-1n
    range={min:lower.toString(),max:upper.toString()}
    if((lo||hi)&&u&&bu&&u!==bu)errors.push('幅の単位と上下限の単位が異なります。換算根拠を確認してください。')
    else {
      if(lo&&hi&&BigInt(lo)>BigInt(hi))errors.push('下限が上限を超えています。')
      if(u&&bu&&(lo&&(BigInt(lo)<lower||BigInt(lo)>upper)||hi&&(BigInt(hi)<lower||BigInt(hi)>upper)))
        errors.push('上下限が指定幅の表現範囲を超えています。')
    }
  }
  if(!u)notes.push('幅の単位は未指定です。')
  if((lo||hi)&&!bu)notes.push('上下限の単位は未指定です。')
  if((lo||hi)&&(!u||!bu))notes.push('単位が未指定のため、上下限と表現範囲の比較は未確定です。')
  const candidate=errors.length?null:[
    w+' bit',signedness==='signed'?'signed':'unsigned','単位 '+(u||'未指定'),
    '下限 '+(lo||'未指定'),'上限 '+(hi||'未指定'),'上下限単位 '+(bu||'未指定')
  ].join(' / ')
  return {range,errors,notes,candidate}
}

export function mountNumericConstraintPreview(doc,parent,onApply){
  const details=doc.createElement('details'), summary=doc.createElement('summary')
  summary.textContent='数値の幅と上下限を確認';details.append(summary);parent.append(details)
  const grid=doc.createElement('div')
  grid.style.cssText='display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:8px;margin:8px 0'
  details.append(grid)
  const inputs={}
  for(const [key,label] of [['width','幅 (bit)'],['signedness','符号'],['unit','幅の単位'],
    ['min','下限'],['max','上限'],['boundsUnit','上下限の単位']]){
    const row=doc.createElement('label'), input=doc.createElement(key==='signedness'?'select':'input')
    row.style.cssText='display:flex;flex-direction:column;gap:4px;min-width:0'
    input.style.minWidth='0'
    row.append(doc.createTextNode(label+' '))
    input.setAttribute('aria-label',label)
    if(key==='signedness'){
      for(const [value,text] of [['','未指定'],['signed','符号付き'],['unsigned','符号なし']]){
        const option=doc.createElement('option');option.value=value;option.textContent=text;input.append(option)
      }
    }else {input.type='text';input.maxLength=key==='min'||key==='max'?1235:128}
    inputs[key]=input;row.append(input);grid.append(row)
  }
  const show=doc.createElement('button'), apply=doc.createElement('button'), output=doc.createElement('pre')
  show.type=apply.type='button';show.textContent='境界をプレビュー';apply.textContent='幅欄をプレビュー内容で置換'
  apply.disabled=true;output.style.cssText='white-space:pre-wrap;overflow-wrap:anywhere;padding:8px;background:var(--bar);color:var(--text)'
  output.setAttribute('role','status')
  let result=null
  const invalidate=()=>{result=null;apply.disabled=true;output.textContent=''}
  for(const input of Object.values(inputs)){input.oninput=invalidate;input.onchange=invalidate}
  show.onclick=()=>{
    result=numericConstraintPreview(Object.fromEntries(Object.entries(inputs).map(([k,v])=>[k,v.value])))
    output.textContent=[result.range?'表現範囲 '+result.range.min+' 〜 '+result.range.max:null,
      ...result.errors,...result.notes,result.candidate].filter(Boolean).join('\n')
    apply.disabled=!result.candidate
  }
  apply.onclick=()=>{if(result?.candidate){onApply(result.candidate);apply.disabled=true}}
  details.append(show,output,apply)
}
