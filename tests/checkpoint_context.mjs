import assert from 'node:assert/strict'
import {stimulusForCheckpoint,stimulusTiming} from '../viewer/state/checkpoint-context.mjs'

const pattern={stimulus:[{id:'ST-1',event:'posedge clk',repeat:3,action:'write'},
  {id:'ST-2',event:'negedge clk',repeat:1,action:'read'}]}
assert.equal(stimulusForCheckpoint(pattern,{stimulusRef:'ST-2'}),pattern.stimulus[1])
assert.equal(stimulusForCheckpoint(pattern,{stimulusRef:'UNKNOWN'}),null)
assert.equal(stimulusForCheckpoint(pattern,{}),null)
assert.equal(stimulusForCheckpoint({}, {stimulusRef:'ST-1'}),null)
assert.equal(stimulusTiming(pattern.stimulus[0]),'posedge clk · 繰返し 3 回')
assert.equal(stimulusTiming(null),'')
console.log('Checkpoint stimulus context: PASS')
