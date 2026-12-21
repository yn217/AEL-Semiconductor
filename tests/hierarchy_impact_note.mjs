import assert from 'node:assert/strict'
import {impactNote} from '../viewer/hierarchy.js'

assert.equal(impactNote(null),null)                                                    // no baseline snapshot
assert.equal(impactNote('x'),null)
assert.equal(impactNote({scope:'none',affectedPaths:[]}),null)                         // nothing changed: no note
assert.equal(impactNote({scope:'unknown'}),null)
const local=impactNote({scope:'instances',lowerBound:true,changedFiles:['ART-1','ART-2'],affectedPaths:['top','top.u'],affectedPathsTotal:2})
assert.deepEqual(local.paths,['top','top.u'])
assert.match(local.text,/2 件/); assert.match(local.text,/ファイル 2 件/); assert.match(local.text,/これより多い可能性/)   // lower bound is stated
const all=impactNote({scope:'all',changedFiles:[],affectedPaths:['top'],affectedPathsTotal:300})
assert.match(all.text,/すべてのインスタンス（300 件）/); assert.doesNotMatch(all.text,/これより多い/)
const capped=impactNote({scope:'instances',changedFiles:['A'],affectedPaths:Array.from({length:500},(_,i)=>'p'+i),affectedPathsTotal:500})
assert.equal(capped.paths.length,100)                                                  // the list is bounded
assert.match(capped.text,/先頭 100 件のみ表示/)                                        // a capped list says so
assert.doesNotMatch(local.text,/のみ表示/)                                             // a complete list does not
const cappedAll=impactNote({scope:'all',affectedPaths:Array.from({length:300},(_,i)=>'p'+i),affectedPathsTotal:300})
assert.equal(cappedAll.paths.length,100); assert.match(cappedAll.text,/先頭 100 件のみ表示/)
const none=impactNote({scope:'instances',changedFiles:['A'],affectedPaths:[],affectedPathsTotal:0})
assert.match(none.text,/見つかりませんでした/); assert.doesNotMatch(none.text,/0 件/)
assert.deepEqual(impactNote({scope:'instances',affectedPaths:['a',0,{},null,'b'],affectedPathsTotal:2}).paths,['a','b'])   // non-strings dropped
console.log('impact note ok')
