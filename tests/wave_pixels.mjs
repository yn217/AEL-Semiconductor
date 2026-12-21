import assert from 'node:assert/strict'
import {wavePixels} from '../viewer/wave-pixels.mjs'

const events=[['0','0'],['11','1'],['12','0'],['13','x'],['14','0'],['75','1'],['100',null]]
const pixels=wavePixels(events,0n,100n,10)
assert.deepEqual(pixels.map(p=>[p.x,p.count,p.min,p.max,p.unknown,p.last]),[
  [1,4,0n,1n,true,'0'],[7,1,0n,1n,false,'1']
])
const large=9223372036854775700n
assert.equal(wavePixels([[String(large),'00'],[String(large+1n),'11'],[String(large+10n),null]],
  large,large+10n,10)[0].x,1)
assert.deepEqual(wavePixels(events,0n,0n,10),[])
console.log('Wave pixel aggregation: PASS')
