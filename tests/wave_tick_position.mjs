import assert from 'node:assert/strict'
import {waveTickAt} from '../viewer/features/waveform/wave-window.mjs'

const start=9007199254740993n, end=start+1000000000000000000n
assert.equal(waveTickAt(180,180,1192,start,end),start)
assert.equal(waveTickAt(680,180,1192,start,end),start+(end-start)/2n)
assert.equal(waveTickAt(1180,180,1192,start,end),end)
assert.equal(waveTickAt(-20,180,1192,start,end),start)
assert.equal(waveTickAt(2000,180,1192,start,end),end)
assert.equal(waveTickAt(680,180,1192,start,start),start)
assert.equal(waveTickAt(680,180,100,start,end),start)
