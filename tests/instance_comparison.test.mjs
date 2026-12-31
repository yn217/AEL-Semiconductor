import test from 'node:test'
import assert from 'node:assert/strict'
import {compareInstanceFields} from '../viewer/components/instance-comparison.mjs'

test('same definition widths distinguish known differences from missing evidence',()=>{
  const rows=compareInstanceFields([
    {parameters:{WIDTH:'8'},ports:[{name:'data',width:8,direction:'input'}],portsTruncated:false},
    {parameters:{WIDTH:'16'},ports:[{name:'data',width:16,direction:'input'}],portsTruncated:false},
    {parameters:{},ports:[],portsTruncated:true}
  ])
  const width=rows.find(r=>r.key==='port width data')
  assert.equal(width.state,'different')
  assert.equal(width.hasUnknown,true)
  assert.deepEqual(width.values.map(v=>v.state),['known','known','unknown'])
  assert.equal(rows.find(r=>r.key==='port direction data').state,'unknown')
  assert.equal(rows.find(r=>r.key==='parameter WIDTH').state,'different')
})

test('unknown width does not imply a width change',()=>{
  const rows=compareInstanceFields([
    {ports:[{name:'data',width:8}],portsTruncated:false},
    {ports:[{name:'data',width:null}],portsTruncated:false}
  ])
  assert.equal(rows.find(r=>r.key==='port width data').state,'unknown')
  const absent=compareInstanceFields([
    {ports:[{name:'data',width:8}],portsTruncated:false},
    {ports:[],portsTruncated:false}
  ])
  assert.equal(absent.find(r=>r.key==='port width data').values[1].state,'absent')
})

test('frontend direction enums compare with canonical directions',()=>{
  const rows=compareInstanceFields([
    {ports:[{name:'a',width:8,direction:'ArgumentDirection.In'}]},
    {ports:[{name:'a',width:16,direction:'input'}]}
  ])
  assert.equal(rows.find(r=>r.key==='port direction a').state,'same')
  assert.equal(rows.find(r=>r.key==='port width a').state,'different')
})

test('type parameters and unresolved bindings use frontend resolution',()=>{
  const rows=compareInstanceFields([
    {parameterBindings:[{parameterRef:'T',resolution:'resolved',value:'logic [7:0]',source:'default',typeRef:'logic [7:0]'}]},
    {parameters:{T:'guessed'},parameterBindings:[{parameterRef:'T',resolution:'unknown'}]}
  ])
  const value=rows.find(r=>r.key==='parameter T')
  assert.deepEqual(value.values.map(v=>v.state),['known','unknown'])
  assert.equal(value.state,'unknown')
  assert.equal(rows.find(r=>r.key==='parameter source T').hasUnknown,true)
})
