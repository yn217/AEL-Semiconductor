// Radix switching for numeric trace rows. Values come from Core; unknown stays unknown.
export function formatNumeric(value,width,radix,fractionBits=0){
  if(value==null||!Number.isInteger(width)||width<1)return 'unknown'
  let v
  try{v=BigInt(value)}catch{return 'unknown'}
  const mod=1n<<BigInt(width), lo=-(mod>>1n), hi=(mod>>1n)-1n
  if(v<lo||v>=mod)return 'unknown'
  const raw=v<0n?v+mod:v
  const signed=raw>hi?raw-mod:raw
  if(radix==='hex')return '0x'+raw.toString(16).padStart(Math.ceil(width/4),'0')
  if(radix==='real'){
    if(!Number.isInteger(fractionBits)||fractionBits<0)return 'unknown'
    return String(Number(signed)/2**fractionBits)
  }
  if(radix==='signed')return String(signed)
  if(radix==='unsigned')return String(raw)
  return 'unknown'
}
export function traceRow(row,radix){
  const cols=['input','intermediate','expected','actual']
  return Object.fromEntries(cols.map(c=>[c,row[c]==null?'unknown':formatNumeric(row[c],row.width,radix,row.fractionBits)]))
}
