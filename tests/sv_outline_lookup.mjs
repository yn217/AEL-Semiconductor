import assert from 'node:assert/strict'
import {precedingOutlineUnit} from '../viewer/rendering/sv-outline.mjs'

const total=1_000_003, size=50
for(const line of [1,2,100,101,999_999,2_000_005,3_000_000]){
  let calls=0
  const read=async start=>{
    calls++
    return {total,items:Array.from({length:Math.max(0,Math.min(size,total-start))},
      (_,i)=>({name:'unit'+(start+i),line:2*(start+i)+2}))}
  }
  const unit=await precedingOutlineUnit(read,line,size)
  const index=Math.min(total-1,Math.floor((line-2)/2))
  assert.equal(unit?.line??null,index<0?null:2*index+2)
  assert.ok(calls<=17,`Too many page requests: ${calls}`)
}
assert.equal(await precedingOutlineUnit(async()=>({total:0,items:[]}),1),null)
console.log('SV outline lookup: PASS')
