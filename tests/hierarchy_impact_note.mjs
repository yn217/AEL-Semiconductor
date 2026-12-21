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
console.log('impact note ok')
