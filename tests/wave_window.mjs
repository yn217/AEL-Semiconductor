import assert from 'node:assert/strict'
import {moveWindow,zoomWindow} from '../viewer/features/waveform/wave-window.mjs'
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
console.log('Wave windows: PASS')
