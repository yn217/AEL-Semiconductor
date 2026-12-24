import {buildHighlightIndex,buildPackedHighlight} from '../rendering/span-index.js'

self.onmessage=({data:{ticket,artifact,spans,packed}})=>{
  try {
    if(packed) {
      const index=buildPackedHighlight(artifact,packed)
      self.postMessage({ticket,index},[index.packed.buffer])
      return
    }
    const anchors=spans.map(span=>({snapshot:{span}}))
    self.postMessage({ticket,index:buildHighlightIndex(artifact,anchors)})
  } catch(error) {
    self.postMessage({ticket,error:String(error)})
  }
}
