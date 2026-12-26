import assert from 'node:assert/strict'
import {compareJudgments} from '../viewer/features/ai-review/ai-judgment-compare.mjs'

const span={startLine:1,startColumn:1,endLine:2,endColumn:1}
const base={snapshotId:'s',profileId:'p',requirementId:'R1',targetId:'R1',inputDigest:'d1'}
const mk=(modelId,verdict,findings=[],extra={})=>({...base,modelId,verdict,findings,...extra})
const f=(artifactId,s=span)=>({artifactId,span:s})

let r=compareJudgments([mk('A','supported',[f('x'),f('y')]),mk('B','supported',[f('x')])])
assert.equal(r.groups[0].conclusion,'agree')
assert.deepEqual(r.groups[0].evidence.map(e=>e.shared),[true,false])
assert.deepEqual(r.groups[0].evidence[1].models,['A'])
r=compareJudgments([mk('A','supported'),mk('B','supported'),mk('C','contradicted')])
assert.equal(r.groups[0].conclusion,'disagree');assert.equal('winner' in r.groups[0],false)
assert.equal(compareJudgments([mk('A','supported'),mk('B','insufficient')]).groups[0].conclusion,'unknown')
assert.equal(compareJudgments([mk('A','insufficient'),mk('B','insufficient')]).groups[0].conclusion,'unknown')
r=compareJudgments([mk('A','supported'),mk('B','contradicted',[],{inputDigest:'d2'})])
assert.equal(r.inputDiffers,true);assert.equal(r.groups.length,2)
assert.equal(r.groups[0].conclusion,'single');assert.equal(r.groups[1].conclusion,'single')
assert.equal(compareJudgments([mk('A','supported'),mk('B','supported',[],{snapshotId:'t'})]).groups.length,2)
r=compareJudgments([mk('A','supported',[f('x')]),mk('B','supported',[f('x',{...span,endColumn:9})])])
assert.equal(r.groups[0].evidence.length,2)
r=compareJudgments([mk('A','supported',[{...f('x'),category:'reset',issue:'A',impact:'one'}]),
  mk('B','supported',[{...f('x'),category:'timing',issue:'B',impact:'two'}])])
assert.deepEqual(r.groups[0].evidence[0].findings.map(f=>[f.model,f.category,f.issue]),
  [['A','reset','A'],['B','timing','B']])
assert.deepEqual(compareJudgments([]),{groups:[],inputDiffers:false})
assert.deepEqual(compareJudgments([mk('A','supported',[],{inputDigest:null}),
  mk('B','supported',[],{inputDigest:null})]).groups.map(g=>g.conclusion),['unknown','unknown'])
r=compareJudgments([mk('A','supported',[{artifactId:'x'}]),mk('B','supported',[{artifactId:'x'}])])
assert.equal(r.groups[0].unlocated,2);assert.deepEqual(r.groups[0].evidence,[])
assert.equal(compareJudgments([mk('A','supported',[],{targetId:'a/b',inputDigest:'c'}),
  mk('B','supported',[],{targetId:'a',inputDigest:'b/c'})]).groups.length,2)
console.log('ok')
