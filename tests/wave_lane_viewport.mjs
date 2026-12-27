import assert from 'node:assert/strict'
import {waveLaneViewport,waveLaneAt} from '../viewer/features/waveform/wave-window.mjs'

assert.deepEqual(waveLaneViewport(0,168,0),{first:0,last:0,top:0,bottom:70,height:70,count:0})
assert.deepEqual(waveLaneViewport(0,168,1000),{
  first:0,last:7,top:0,bottom:320,height:42026,count:1000
})
for(const count of [1,10,100,1000,100000]){
  const height=Math.max(70,26+count*42)
  for(const scroll of [0,1,26,42,168,Math.floor(height/2),height-168,height]){
    const view=waveLaneViewport(scroll,168,count)
    assert.ok(view.first>=0&&view.last<=count&&view.first<=view.last)
    assert.ok(view.top<=Math.max(0,scroll))
    assert.ok(view.bottom>=Math.min(height,Math.max(0,scroll)+168))
    assert.ok(view.bottom-view.top<=168+42*8+26)
    if(view.first<view.last){
      const y=26+view.first*42+21
      assert.equal(waveLaneAt(y-view.top+view.top,26,42,count),view.first)
    }
  }
}
assert.throws(()=>waveLaneViewport(0,-1,1),RangeError)
assert.throws(()=>waveLaneViewport(0,100,-1),RangeError)
assert.throws(()=>waveLaneViewport(0,100,1,26,0),RangeError)
