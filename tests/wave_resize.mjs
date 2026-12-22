import assert from 'node:assert/strict'
import {createWaveResizeScheduler} from '../viewer/features/waveform/wave-resize.mjs'

let size=[600,1], next=0, draws=0
const frames=new Map()
const resize=createWaveResizeScheduler(()=>size,()=>draws++,
  cb=>{frames.set(++next,cb);return next},id=>frames.delete(id))
function flush(){const callbacks=[...frames.values()];frames.clear();for(const cb of callbacks)cb()}
resize.notify();resize.notify();assert.equal(frames.size,1)
flush();assert.equal(draws,1)
resize.notify();flush();assert.equal(draws,1)
size=[800,1];resize.notify();flush();assert.equal(draws,2)
size=[800,2];resize.notify();flush();assert.equal(draws,3)
resize.notify();resize.reset();flush();assert.equal(draws,3)
size=null;resize.notify();flush();assert.equal(draws,3)
size=[800,2];resize.notify();flush();assert.equal(draws,4)
console.log('Wave resize scheduling: PASS')
