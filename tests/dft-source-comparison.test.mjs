import test from 'node:test'
import assert from 'node:assert/strict'
import {dftTables,selectDftRow,dftScopeState} from '../viewer/features/contracts/dft-contract.mjs'

test('report selection preserves both specification and report anchors',()=>{
  const empty={rows:[],findings:[]}
  const tables=dftTables({modes:empty,chains:empty,memories:empty,report:{findings:[],
    rows:[{id:'T1',anchorRef:'SPEC-1',reportAnchorRef:'REPORT-1',span:{startLine:2,endLine:3}}]}})
  assert.deepEqual(selectDftRow(tables,'report','T1'),{
    id:'T1',anchorRef:'SPEC-1',reportAnchorRef:'REPORT-1',span:{startLine:2,endLine:3}})
  assert.equal(selectDftRow(tables,'report','missing'),null)
})

test('scope is current only when both version and profile are present and equal',()=>{
  const current={snapshot:'S1',profile:'P1'}
  assert.equal(dftScopeState(current,current),'current')
  assert.equal(dftScopeState(current,{...current,profile:'P2'}),'stale')
  assert.equal(dftScopeState(current,{...current,snapshot:'S2'}),'stale')
  assert.equal(dftScopeState({},{}),'unknown')
  assert.equal(dftScopeState(current,{snapshot:'S1'}),'unknown')
})
