import {svWindowAnalysis} from './sv-lex.mjs'

self.onmessage=({data:{rows,initial}})=>{
  try{self.postMessage({analysis:svWindowAnalysis(rows,initial)})}
  catch(error){self.postMessage({error:String(error)})}
}
