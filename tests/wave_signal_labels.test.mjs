import assert from 'node:assert/strict'
import {waveSignalLabels} from '../viewer/features/waveform/wave-signal-labels.mjs'
const signals=[{id:2,name:'top.b.same_long_signal_name'},{id:1,name:'top.a.same_long_signal_name'},
  {id:3,name:'reset'},{id:4,name:'same_long_signal_name #1'}]
const labels=waveSignalLabels(signals)
assert.equal(new Set(labels.values()).size,4)
assert.equal(labels.get(3),'reset')
const reversed=waveSignalLabels([...signals].reverse())
for(const signal of signals)assert.equal(labels.get(signal.id),reversed.get(signal.id))
const duplicate=waveSignalLabels([{id:1,name:'same'},{id:2,name:'same'}])
assert.notEqual(duplicate.get(1),duplicate.get(2))
assert.ok([...labels.values()].every(s=>Array.from(s).length<=24))
