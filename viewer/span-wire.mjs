export function unpackDisplaySpans(payload,artifact) {
  if(payload?.format!=='span4'||!(Array.isArray(payload.spans)||ArrayBuffer.isView(payload.spans))||payload.spans.length%4)
    throw Error('Invalid display spans')
  const data=payload.spans, anchors=[]
  for(let i=0;i<data.length;i+=4) {
    const startLine=data[i],startColumn=data[i+1],endLine=data[i+2],endColumn=data[i+3]
    anchors.push({kind:'Anchor',valid:true,artifact,snapshot:{span:{startLine,startColumn,endLine,endColumn}}})
  }
  return anchors
}
const littleEndian=new Uint8Array(new Uint16Array([1]).buffer)[0]===1
export async function readDisplaySpans(response) {
  if(!response.ok)throw Error('Display ranges unavailable')
  const buffer=await response.arrayBuffer()
  if(buffer.byteLength%32)throw Error('Invalid display spans')
  if(littleEndian)return {format:'span4',spans:new Float64Array(buffer)}
  const view=new DataView(buffer),spans=new Float64Array(buffer.byteLength/8)
  for(let i=0;i<spans.length;i++)spans[i]=view.getFloat64(i*8,true)
  return {format:'span4',spans}
}
