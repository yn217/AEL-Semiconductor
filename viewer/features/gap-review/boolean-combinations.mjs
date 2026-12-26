// Enumerate only explicitly selected scalar signals. No output values are inferred.
export function booleanCombinationPage(names,start=0,size=32){
  if(!Array.isArray(names)||!names.length||names.length>8||new Set(names).size!==names.length||
    names.some(name=>!/^[A-Za-z_][A-Za-z0-9_$]{0,255}$/.test(name))||
    !Number.isSafeInteger(start)||start<0||!Number.isSafeInteger(size)||size<1||size>64)
    throw Error('信号またはページ範囲が無効です。')
  const total=2**names.length, rows=[]
  for(let i=start;i<Math.min(start+size,total);i++){
    const values=names.map((_,bit)=>(i>>(names.length-bit-1))&1)
    rows.push({values,expression:names.map((name,bit)=>`${name} == 1'b${values[bit]}`).join(' && ')})
  }
  return {rows,total,next:start+size<total?start+size:null}
}
