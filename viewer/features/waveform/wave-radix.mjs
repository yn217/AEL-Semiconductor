// VCD vectors may omit leading zeroes or repeat X/Z in the high bits.
export function formatWaveValue(value,width,radix='binary'){
  if(value==null)return '未観測'
  const bits=String(value).toLowerCase()
  if(!/^[01xz]+$/.test(bits)||!Number.isInteger(width)||width<1||width>65536)return String(value)
  if(bits.length>width)return 'b'+bits
  const padded=bits.padStart(width,/^[xz]/.test(bits)?bits[0]:'0')
  if(radix==='binary')return padded
  // Numeric conversion must never turn unknown bits into zeros.
  if(/[xz]/.test(padded))return 'b'+padded
  if(radix==='hex')return '0x'+BigInt('0b'+padded).toString(16).padStart(Math.ceil(width/4),'0')
  if(radix==='unsigned'||radix==='signed'){
    if(width>4096)return 'b'+padded
    let number=BigInt('0b'+padded)
    if(radix==='signed'&&padded[0]==='1')number-=1n<<BigInt(width)
    return String(number)
  }
  return padded
}

// Cursor movement often stays within the same sparse transition interval.
// Keep only the last full value so wide buses are not reformatted every frame.
export function createWaveValueFormatter(){
  let last=null
  return (value,width,radix='binary')=>{
    if(last&&last.value===value&&last.width===width&&last.radix===radix)return last.text
    const text=formatWaveValue(value,width,radix)
    last={value,width,radix,text}
    return text
  }
}

// Keep cursor feedback readable for very wide buses. The complete formatted
// value remains available in the explicit value inspector.
export function waveValuePreview(formatted,maxLength=128){
  if(!Number.isSafeInteger(maxLength)||maxLength<8)throw RangeError('Invalid preview length')
  const text=String(formatted)
  if(text.length<=maxLength)return {text,truncated:false}
  const left=Math.ceil((maxLength-1)/2),right=maxLength-1-left
  return {text:text.slice(0,left)+'…'+text.slice(-right),truncated:true}
}


// A VCD tick's final value has no implied simulator scheduling phase.
// Unknown bits are compared literally and never establish a functional pass.
export function compareWaveSample(actual,expected,width){
  if(actual==null||typeof expected!=='string'||!Number.isSafeInteger(width)||width<1||width>65536)
    return 'UNAVAILABLE'
  const a=String(actual).toLowerCase(),e=expected.toLowerCase()
  if(!/^[01xz]+$/.test(a)||!/^[01xz]+$/.test(e)||a.length>width||e.length!==width)return 'UNAVAILABLE'
  const padded=a.padStart(width,/^[xz]/.test(a)?a[0]:'0')
  if(/[xz]/.test(padded+e))return padded===e?'FOUR_STATE_MATCH':'UNKNOWN'
  return padded===e?'MATCH':'DIFFERENT'
}
