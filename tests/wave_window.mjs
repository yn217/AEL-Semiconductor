import assert from 'node:assert/strict'
import {moveWindow,zoomWindow,failureWaveWindow} from '../viewer/features/waveform/wave-window.mjs'
assert.deepEqual(moveWindow(3n,13n,25n,-1),[0n,10n])
assert.deepEqual(moveWindow(10n,20n,25n,1),[15n,25n])
assert.deepEqual(moveWindow(5n,5n,9n,1),[6n,6n])
assert.deepEqual(zoomWindow(10n,30n,40n,11n),[10n,16n])
assert.deepEqual(zoomWindow(10n,30n,40n),[15n,25n])
const big=9223372036854775807n
assert.deepEqual(moveWindow(big-20n,big-10n,big,1),[big-10n,big])
assert.deepEqual(zoomWindow(big-20n,big,big,big),[big-5n,big])
assert.throws(()=>moveWindow(4n,2n,10n,1),RangeError)
assert.throws(()=>zoomWindow(0n,11n,10n),RangeError)
const failure={runId:'R1',profileId:'P',tick:50,range:{runId:'R1',start:45,end:55}}
const runs=[{runId:'R1',profileId:'P'}]
assert.deepEqual(failureWaveWindow(failure,runs,100n),{status:'ok',tick:50n,start:45n,end:55n})
assert.equal(failureWaveWindow(failure,[{runId:'R2',profileId:'P'}],100n).status,'run-unconfirmed')
assert.equal(failureWaveWindow({...failure,tick:101},runs,100n).status,'time-unconfirmed')
assert.deepEqual(failureWaveWindow({...failure,range:null},runs,55n),{status:'ok',tick:50n,start:40n,end:55n})
console.log('Wave windows: PASS')
