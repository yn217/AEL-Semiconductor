import {svWindowAnalysis,packSvAnalysis} from '../rendering/sv-lex.mjs'

self.onmessage=({data:{rows,initial}})=>{
  try{
    const analysis=packSvAnalysis(svWindowAnalysis(rows,initial))
    self.postMessage({packed:analysis},[analysis.offsets.buffer,analysis.data.buffer])
  }
  catch(error){self.postMessage({error:String(error)})}
}
