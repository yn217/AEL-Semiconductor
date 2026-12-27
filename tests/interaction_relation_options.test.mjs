import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {relationOptions,isSelectedRelationPair} from '../viewer/features/operation-combination/interaction-preview.mjs'

test('relation kinds are shown as a tab group, not a select',()=>{
  const source=readFileSync(new URL('../viewer/features/operation-combination/interaction-preview.mjs',import.meta.url),'utf8')
  assert.match(source,/data-kind-tabs role="group"/)
  assert.doesNotMatch(source,/<select data-kind>/)
})

test('every relation kind stays selectable in a fixed order',()=>{
  const options=relationOptions(['same_edge','before'])
  assert.deepEqual(options.map(o=>o.value),['same_edge','before','during','overlap','interrupted_by'])
  assert.deepEqual(options.filter(o=>o.registered).map(o=>o.label),['同 edge','前後'])
})

test('unregistered duplicate and interruption kinds are labelled as unregistered',()=>{
  const options=relationOptions(['same_edge','before'])
  assert.deepEqual(options.filter(o=>!o.registered).map(o=>o.label),['実行中 · 未登録','重複 · 未登録','中断 · 未登録'])
})

test('registered duplicate and interruption kinds drop the unregistered label',()=>{
  const options=relationOptions(['overlap','interrupted_by'])
  assert.equal(options.find(o=>o.value==='overlap').label,'重複')
  assert.equal(options.find(o=>o.value==='interrupted_by').label,'中断')
})

test('an empty registration still offers every kind',()=>{
  const options=relationOptions([])
  assert.equal(options.length,5)
  assert.equal(options.filter(o=>o.registered).length,0)
})

test('switching relation preserves operation selection without reversing directed pairs',()=>{
  assert.equal(isSelectedRelationPair(['A','B'],'A','B','before'),true)
  assert.equal(isSelectedRelationPair(['A','B'],'B','A','before'),false)
  assert.equal(isSelectedRelationPair(['A','B'],'B','A','same_edge'),true)
  assert.equal(isSelectedRelationPair(['A','A'],'A','A','same_edge'),true)
  assert.equal(isSelectedRelationPair(null,'A','B','same_edge'),false)
})
