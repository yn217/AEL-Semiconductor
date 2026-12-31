import assert from 'node:assert/strict'
import {compareJudgments} from '../viewer/features/ai-review/ai-judgment-compare.mjs'
import {createAiDecisionSession,renderAiEvidenceComparison} from '../viewer/features/ai-review/ai-judgment-evidence.mjs'

const span={startLine:1,startColumn:1,endLine:2,endColumn:1}
const base={snapshotId:'s',profileId:'p',requirementId:'R1',targetId:'R1',inputDigest:'d1'}
const mk=(modelId,verdict,findings=[],extra={})=>({...base,modelId,verdict,findings,
  citations:{citations:findings.filter(f=>f.span).map(f=>({...f,status:'exact_match'}))},...extra})
const f=(artifactId,s=span)=>({artifactId,span:s})

let r=compareJudgments([mk('A','supported',[f('x'),f('y')]),mk('B','supported',[f('x')])])
assert.equal(r.groups[0].conclusion,'agree')
assert.deepEqual(r.groups[0].evidence.map(e=>e.shared),[true,false])
assert.deepEqual(r.groups[0].evidence[1].models,['A'])
r=compareJudgments([mk('A','supported'),mk('B','supported'),mk('C','contradicted')])
assert.equal(r.groups[0].conclusion,'disagree');assert.equal('winner' in r.groups[0],false)
assert.equal(compareJudgments([mk('A','supported'),mk('B','insufficient')]).groups[0].conclusion,'unknown')
assert.equal(compareJudgments([mk('A','insufficient'),mk('B','insufficient')]).groups[0].conclusion,'unknown')
r=compareJudgments([mk('A','supported'),mk('B','contradicted'),mk('C','insufficient')])
assert.equal(r.groups[0].conclusion,'disagree');assert.equal(r.groups[0].hasUnknown,true)
r=compareJudgments([mk('A','supported'),mk('A','contradicted')])
assert.deepEqual(r.groups[0].duplicateModels,['A']);assert.equal('A' in r.groups[0].verdicts,false)
assert.equal(compareJudgments([mk('A','supported',[f('x',{...span,endLine:0})]),
  mk('B','supported',[f('x')],{citations:{citations:[]}})]).groups[0].unlocated,2)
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
assert.deepEqual(compareJudgments([]),{groups:[],inputDiffers:false,differs:[]})
r=compareJudgments([mk('A','supported'),mk('B','supported',[],{inputDigest:'d2',questionId:'Q2'})])
assert.deepEqual(r.differs,['inputDigest','questionId'])
assert.equal(compareJudgments([mk('A','supported',[],{questionId:'Q1'}),mk('B','contradicted',[],{questionId:'Q1'})]).groups[0].conclusion,'disagree')
assert.equal(compareJudgments([mk('A','supported',[],{questionId:'Q1'}),mk('B','supported',[],{questionId:'Q2'})]).groups.length,2)
assert.deepEqual(compareJudgments([mk('A','supported'),mk('B','supported')]).differs,[])

const fakeEl=tag=>({tag,children:[],textContent:'',style:{},dataset:{},className:'',attrs:{},
  setAttribute(k,v){this.attrs[k]=v},append(...xs){this.children.push(...xs)},replaceChildren(...xs){this.children=[...xs]},
  get text(){return this.textContent+this.children.map(c=>c.text).join('\n')}})
const fakeDoc={createElement:fakeEl,activeElement:null}
const screen=results=>renderAiEvidenceComparison(fakeDoc,results,{session:createAiDecisionSession()}).text
const sameInput=verdicts=>verdicts.map(([modelId,verdict],i)=>mk(modelId,verdict,[],{summary:'s'+i}))
assert.match(screen(sameInput([['A','supported'],['B','supported']])),/結論一致/)
assert.match(screen(sameInput([['A','supported'],['B','contradicted']])),/結論不一致/)
assert.match(screen(sameInput([['A','supported'],['B','insufficient']])),/未知/)
assert.doesNotMatch(screen(sameInput([['A','supported'],['B','supported']])),/入力版ごとに分離/)
const otherInput=[mk('A','supported',[],{inputDigest:'d1',questionId:'Q1'}),mk('B','supported',[],{inputDigest:'d2',questionId:'Q1'})]
assert.match(screen(otherInput),/入力版ごとに分離しています。条件差 · 入力版/)
assert.match(screen([mk('A','supported',[],{questionId:'Q1'}),mk('B','supported',[],{questionId:'Q2'})]),/条件差 · 質問/)
assert.match(screen([mk('A','supported',[],{limitations:['RTL未確認']})]),/制約 · RTL未確認/)
assert.doesNotMatch(screen([mk('A','supported')]),/制約 ·/)
assert.deepEqual(compareJudgments([mk('A','supported',[],{inputDigest:null}),
  mk('B','supported',[],{inputDigest:null})]).groups.map(g=>g.conclusion),['unknown','unknown'])
r=compareJudgments([mk('A','supported',[{artifactId:'x'}]),mk('B','supported',[{artifactId:'x'}])])
assert.equal(r.groups[0].unlocated,2);assert.deepEqual(r.groups[0].evidence,[])
assert.equal(compareJudgments([mk('A','supported',[],{targetId:'a/b',inputDigest:'c'}),
  mk('B','supported',[],{targetId:'a',inputDigest:'b/c'})]).groups.length,2)
console.log('ok')

{
  const missing=compareJudgments([mk('A','supported',[],{inputDigest:''}),
    mk('B','contradicted',[],{inputDigest:42})])
  assert.equal(missing.groups.length,2)
  assert.ok(missing.groups.every(group=>group.conclusion==='unknown'))
}
