import test from 'node:test'
import assert from 'node:assert/strict'
import {dftTables,selectDftRow} from '../viewer/features/contracts/dft-contract.mjs'

test('DFT selection preserves distinct RTL and verification targets',()=>{
  const empty={rows:[],findings:[]}
  const tables=dftTables({modes:empty,chains:empty,report:empty,memories:{findings:[],rows:[
    {id:'M',anchorRef:'SPEC',rtlAnchorRefs:['RTL-1','RTL-2'],patternAnchorRefs:['PAT']}
  ]}})
  assert.deepEqual(selectDftRow(tables,'memories','M'),{
    id:'M',anchorRef:'SPEC',span:null,rtlAnchorRefs:['RTL-1','RTL-2'],patternAnchorRefs:['PAT']})
})
