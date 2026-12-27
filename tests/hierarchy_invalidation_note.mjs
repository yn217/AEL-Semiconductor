import assert from 'node:assert/strict'
import {invalidationNote,elaborationStorageKey} from '../viewer/components/hierarchy.js'

const parts={tops:'a',defines:'b',parameters:'c',includeDirs:'d',sources:'e',includes:'f'}
const prev={digest:'D1',parts}
assert.equal(invalidationNote(null,{configDigest:'D1'}),null)                       // nothing seen before
assert.equal(invalidationNote(prev,{configDigest:'D1',configParts:parts}),null)     // same configuration stays current
assert.equal(invalidationNote(prev,{configParts:parts}),null)                       // no digest: nothing to compare
const one=invalidationNote(prev,{configDigest:'D2',configParts:{...parts,defines:'x'}})
assert.deepEqual(one.changed,['defines'])
assert.match(one.text,/前回の解析結果は無効/); assert.match(one.text,/変更: define/)
const two=invalidationNote(prev,{configDigest:'D2',configParts:{...parts,tops:'x',sources:'y'}})
assert.deepEqual(two.changed,['tops','sources']); assert.match(two.text,/top、ソース\(filelist\)/)
const modes={...parts,profileId:'p',languageMode:'sv',toolMode:'generic'}
const mode=invalidationNote({digest:'D1',parts:modes},{configDigest:'D2',configParts:{...modes,languageMode:'v2005',toolMode:'lint'}})
assert.deepEqual(mode.changed,['languageMode','toolMode']); assert.match(mode.text,/変更: 言語モード、ツールモード/)
const profile=invalidationNote({digest:'D1',parts:modes},{configDigest:'D2',configParts:{...modes,profileId:'q'}})
assert.deepEqual(profile.changed,['profileId']); assert.match(profile.text,/変更: profile/)
// Digest differs but no part does (parser version) and old results without parts are reported honestly.
assert.match(invalidationNote(prev,{configDigest:'D2',configParts:parts}).text,/パーサの版/)
assert.match(invalidationNote({digest:'D1'},{configDigest:'D2',configParts:parts}).text,/特定できません/)
assert.equal(invalidationNote('bad',{configDigest:'D2'}),null)
assert.equal(elaborationStorageKey('#project=DEMO-FIFO&profile=default&req=R1'),'sael.elaboration.last.DEMO-FIFO.default')
assert.notEqual(elaborationStorageKey('#project=A&profile=default'),elaborationStorageKey('#project=B&profile=default'))
assert.notEqual(elaborationStorageKey('#project=A&profile=p1'),elaborationStorageKey('#project=A&profile=p2'))
assert.equal(elaborationStorageKey('#project=A&profile=p1&req=X&rev=1'),elaborationStorageKey('#project=A&profile=p1&req=Y&rev=2'))  // selection/revision do not matter
assert.equal(elaborationStorageKey(''),'sael.elaboration.last.-.-')
console.log('invalidation note ok')
