import test from 'node:test'
import assert from 'node:assert/strict'
import {basisLines} from '../viewer/features/operation-combination/gap-basis.mjs'

const empty={specEvidence:[],implementationEvidence:[],unfetchedEvidence:[],unconfirmedEvidence:[],unknownEvidence:[]}

test('RTL-only evidence is labelled as inference and not approvable',()=>{
  const lines=basisLines({...empty,approvable:false,reason:'rtl_only',provenance:'implementation',implementationEvidence:['R']})
  assert.ok(lines.includes('根拠由来: RTL由来(推定)'))
  assert.ok(lines.includes('RTL由来(推定): R'))
  assert.ok(lines.includes('RTL由来のみのため正本への承認に使えません。'))
})

test('unfetched specification is listed separately from fetched specification',()=>{
  const lines=basisLines({...empty,approvable:true,reason:null,provenance:'specification',specEvidence:['A'],unfetchedEvidence:['B']})
  assert.ok(lines.includes('取得済みの仕様: A'))
  assert.ok(lines.includes('未取得の仕様: B'))
  assert.ok(lines.includes('仕様根拠があるため承認できます。'))
})

test('gap without anchors never claims a specification basis',()=>{
  const lines=basisLines({...empty,approvable:true,reason:null,provenance:'none'})
  assert.ok(lines.includes('根拠由来: 根拠アンカーなし'))
  assert.ok(lines.includes('仕様根拠がないため承認できません。'))
  assert.ok(!lines.includes('仕様根拠があるため承認できます。'))
})

test('approvable flag alone never shows a specification basis',()=>{
  const lines=basisLines({...empty,approvable:true,reason:null,provenance:'none'})
  assert.ok(!lines.includes('仕様根拠があるため承認できます。'))
  assert.ok(lines.includes('仕様根拠がないため承認できません。'))
  const rtl=basisLines({...empty,approvable:true,reason:null,provenance:'implementation',implementationEvidence:['R']})
  assert.ok(!rtl.includes('仕様根拠があるため承認できます。'))
})

test('missing basis renders nothing',()=>{
  assert.deepEqual(basisLines(undefined),[])
})

test('unresolved RTL and non-specification sources retain their status and references',()=>{
  const lines=basisLines({...empty,approvable:false,reason:'implementation_unit_not_fetched',provenance:'implementation',
    unfetchedImplementationEvidence:['R'],unknownEvidence:['T'],sourceRefs:{R:'ART-RTL',T:'ART-TEST'}})
  assert.ok(lines.includes('未取得のRTL由来(推定): R'))
  assert.ok(lines.includes('不明な根拠: T'))
  assert.ok(lines.includes('原資料 R → ART-RTL'))
  assert.ok(lines.includes('RTL 原文またはアンカーが未取得です。'))
  assert.ok(!lines.includes('RTL由来(推定): R'))
})
