import assert from 'node:assert/strict'
import {impactNote} from '../viewer/components/hierarchy.js'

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

const withConn=impactNote({scope:'instances',changedFiles:['A'],affectedPaths:['top.a'],affectedPathsTotal:1,connectionPaths:['top',7,'top.m'],connectionPathsTotal:2})
assert.deepEqual(withConn.connectionPaths,['top','top.m'])                                                   // non-strings dropped
assert.match(withConn.connectionText,/ポート接続の再確認対象.*2 件/)
const cutConn=impactNote({scope:'instances',changedFiles:['A'],affectedPaths:['x'],affectedPathsTotal:1,connectionPaths:Array.from({length:300},(_,i)=>'c'+i),connectionPathsTotal:300})
assert.equal(cutConn.connectionPaths.length,100)
assert.match(cutConn.connectionText,/300 件.*先頭 100 件のみ/)                                              // cap is announced, total exact
assert.equal(impactNote({scope:'instances',changedFiles:['A'],affectedPaths:['x'],affectedPathsTotal:1}).connectionText,'')   // older server: no section
assert.equal(impactNote({scope:'all',affectedPaths:['x'],affectedPathsTotal:1,connectionPaths:['top'],connectionPathsTotal:1}).connectionText,'')   // 'all' has nothing to narrow
assert.doesNotMatch(withConn.connectionText,/先頭/)                                                         // nothing cut: no cut notice
const zero=impactNote({scope:'instances',changedFiles:['A'],affectedPaths:[],affectedPathsTotal:0,connectionPaths:['top'],connectionPathsTotal:1})
assert.deepEqual(zero.connectionPaths,['top'])                                                              // kept even on the zero-affected branch
assert.match(zero.connectionText,/1 件/)
console.log('connection note ok')

const failed=impactNote({status:'unavailable',reason:'ValueError',baselineSnapshotId:'a'.repeat(64)})
assert.notEqual(failed,null)                                                                 // a failed comparison is shown, not hidden
assert.match(failed.text,/計算できませんでした.*ValueError/); assert.match(failed.text,/影響がないという意味ではありません/)
const staged=impactNote({scope:'instances',changedFiles:['A'],affectedPaths:['top.u0'],affectedPathsTotal:1,unknownPaths:['top'],unknownPathsTotal:1,
  reresolution:[{oldPath:'top.v'}],reresolutionTotal:1,traceCandidates:{status:'unknown',candidates:[]},
  stageResults:[{stage:'definition',state:'narrowed',items:['leaf']},{stage:'trace_candidate',state:'unknown',items:[]}]})
assert.match(staged.unknownText,/未確認のインスタンス: 1 件/)
assert.match(staged.reresolutionText,/再解決候補/); assert.doesNotMatch(staged.reresolutionText,/置き換え済/)
assert.match(staged.traceText,/未確認/)
assert.match(staged.stageText,/definition narrowed/); assert.match(staged.stageText,/trace候補 unknown/)
assert.equal(impactNote({scope:'instances',changedFiles:['A'],affectedPaths:['x'],affectedPathsTotal:1}).unknownText,'')   // older server: no section
const partial=impactNote({scope:'instances',changedFiles:['A'],affectedPaths:['top.u0'],affectedPathsTotal:1,unknownPaths:['top'],unknownPathsTotal:1,
  traceCandidates:{status:'partial',candidates:['T1'],unconfirmed:['T0']},stageResults:[{stage:'trace_candidate',state:'partial',items:['T1']}]})
assert.match(partial.traceText,/実装 trace 候補: 1 件.*未判定/); assert.doesNotMatch(partial.traceText,/対応表がないため/)
assert.match(partial.stageText,/trace候補 partial/)
console.log('staged impact ok')
