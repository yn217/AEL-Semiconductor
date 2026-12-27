import assert from 'node:assert/strict'
import {collectDecisionMatrix,interruptionMessage} from '../viewer/features/decision-table/decision-preview.mjs'

const start=2n**80n+1n,total=start+3n
const signal=new AbortController().signal
const seen=[]
const result=await collectDecisionMatrix(async cursor=>{
  seen.push(cursor)
  if(cursor===start)return {total:String(total),next:String(start+2n),rows:[]}
  return {total:String(total),next:null,rows:[]}
},{rowAxis:'a',colAxis:'b',outputId:'out',signal,start,total:String(total)})
assert.deepEqual(seen,[start,start+2n])
assert.equal(result.scanned,total)
assert.equal(result.complete,true)
assert.match(interruptionMessage(start,total,0n),new RegExp(String(start+1n)))
await assert.rejects(collectDecisionMatrix(async()=>({total:String(total),next:String(start),rows:[]}),
  {rowAxis:'a',colAxis:'b',outputId:'out',signal,start,total:String(total)}))
