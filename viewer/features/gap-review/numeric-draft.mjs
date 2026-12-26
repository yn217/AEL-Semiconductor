// Integer-only preview. Fixed-point rounding and unit conversion require an explicit contract.
export function numericDraft({signal,width,signed,unit,value,min='',max='',limitUnit=''}){
  const integer=s=>typeof s==='string'&&/^-?\d{1,100}$/.test(s.trim())
  if(!/^[A-Za-z_][A-Za-z0-9_$]{0,255}$/.test(signal||'')||!/^\d{1,3}$/.test(String(width))||
    Number(width)<1||Number(width)>256||!['signed','unsigned'].includes(signed)||!unit?.trim()||
    /[\r\n·]/.test(unit)||!integer(value)||min&&!integer(min)||max&&!integer(max))
    throw Error('信号、幅、符号、単位、整数値を確認してください。')
  const bits=BigInt(width), lower=signed==='signed'?-(1n<<(bits-1n)):0n
  const upper=signed==='signed'?(1n<<(bits-1n))-1n:(1n<<bits)-1n
  const n=BigInt(value.trim()), lo=min?BigInt(min.trim()):lower, hi=max?BigInt(max.trim()):upper
  const issues=[]
  if((min||max)&&limitUnit?.trim()!==unit.trim())issues.push('上位制約と単位が一致しません。単位変換は行いません。')
  if(lo>hi||lo<lower||hi>upper)issues.push('指定範囲が幅の表現範囲と整合しません。')
  if(n<lower||n>upper||n<lo||n>hi)issues.push('値が表現範囲または指定範囲を超えています。')
  return {lower:String(lower),upper:String(upper),issues,candidate:issues.length?null:
    `${signal} = ${n} ${unit.trim()} · ${signed} ${width} bit · range ${lo}..${hi}`}
}
