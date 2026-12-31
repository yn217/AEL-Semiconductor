import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {evidenceClaims,evidenceGroups,decisionKey,createAiDecisionSession,renderAiEvidenceComparison,judgmentAnswerIdentity,immutableJudgment}
  from '../viewer/features/ai-review/ai-judgment-evidence.mjs'
import {blindReviewView} from '../viewer/features/ai-review/ai-judgment-evidence.mjs'

const span={startLine:2,startColumn:1,endLine:3,endColumn:1}
const finding={artifactId:'rtl',span,quote:'assign x = y;',issue:'幅が異なる',category:'width',severity:'high'}
const base={snapshotId:'s',profileId:'p',requirementId:'R',targetId:'T',inputDigest:'d',summary:'確認候補'}
const a={...base,taskId:'a',modelId:'A',verdict:'contradicted',findings:[finding]}
const b={...base,taskId:'b',modelId:'B',verdict:'supported',findings:[]}
const blindRows=[a,{...b,reviewRole:'independent_review',passId:'pB'}]
const isolated=blindReviewView(blindRows)
assert.equal(isolated.rows.length,1)
assert.equal(blindReviewView(blindRows,isolated.lanes[1].id).rows[0],blindRows[1])
assert.equal(blindReviewView(blindRows,null,isolated.fingerprint).rows.length,2)
assert.equal(blindReviewView([...blindRows,{...b,attemptId:'new'}],null,isolated.fingerprint).rows.length,1)
const claim=evidenceClaims(a)[1]
assert.equal(claim.references[0],finding)
assert.deepEqual(claim.counterevidence,[])
assert.deepEqual(claim.evidence,[])
assert.equal(evidenceGroups([a,b]).length,1)
assert.equal(evidenceGroups([a,{...b,inputDigest:'other'}]).length,2)
assert.equal(evidenceGroups([{...a,sourceScopeDigest:'scope'},{...b,inputDigest:'other',sourceScopeDigest:'scope'}]).length,1)
assert.equal(evidenceGroups([{...a,sourceScopeDigest:'scope'},{...b,sourceScopeDigest:'other'}]).length,2)
const structured={...a,claims:[{stableId:'C',statement:'主張',anchors:[{anchorId:'A'}],counterevidence:['反例'],conditions:['reset']}]}
assert.deepEqual(evidenceClaims(structured)[0].counterevidence,['反例'])
const aligned=evidenceGroups([structured,{...b,claims:[
  {stableId:'B1',field:'condition',anchors:[{anchorId:'A'}]},
  {stableId:'B2',field:'effect',anchors:[{anchorId:'A'}]}
]}])[0].alignments
assert.equal(aligned.length,1)
assert.ok(aligned[0][0].startsWith('anchor:'))
assert.deepEqual(aligned[0][1].map(e=>e.claim.id),['C','B1','B2'])
const fieldA={...structured,claims:[{stableId:'A1',field:'reset',statement:'条件'},
  {stableId:'A2',field:'reset',statement:'効果'}]}
const fieldB={...structured,modelId:'B',claims:[{stableId:'B1',field:'reset',statement:'条件と効果'}]}
const fieldGroup=evidenceGroups([fieldA,fieldB])[0].alignments
assert.equal(fieldGroup.length,1)
assert.equal(fieldGroup[0][0],'field:reset')
assert.equal(fieldGroup[0][1].length,3)
const session=createAiDecisionSession(), key=decisionKey(a,claim)
assert.throws(()=>session.record(key,a,claim))
session.edit(key,{decision:'hold',reason:' 原文を確認する '})
assert.equal(session.record(key,a,claim).reason,'原文を確認する')
assert.equal(session.recorded(key).decision,'hold')
const proposal=session.createProposal(key,a,claim)
assert.equal(proposal.state,'DRAFT')
session.editProposal(key,'修正候補')
assert.equal(session.proposal(key).text,'修正候補')
assert.equal(claim.statement,proposal.text)
assert.throws(()=>session.createProposal('wrong',a,claim))
const restored=createAiDecisionSession()
restored.restoreState(session.exportState(),k=>k[0]==='s'&&k[1]==='p')
assert.equal(restored.recorded(key).decision,'hold')
assert.equal(restored.proposal(key).text,'修正候補')
const denied=createAiDecisionSession()
denied.restoreState(session.exportState(),()=>false)
assert.equal(denied.proposal(key),null)


session.edit(key,{decision:'accept',reason:'確認'})
assert.throws(()=>session.record(key,{...a,freshness:{state:'stale'}},claim))
assert.throws(()=>session.record('wrong',a,claim))
assert.throws(()=>session.record(key,{...a,validationState:'STALE'},claim))
assert.throws(()=>session.record(key,{...a,validationState:'INVALID'},claim))
const replacement={...a,findings:[{...finding,issue:'別の指摘'}]}
assert.notEqual(judgmentAnswerIdentity(a),judgmentAnswerIdentity(replacement))
assert.notEqual(decisionKey(replacement,claim),key)
assert.throws(()=>session.record(key,replacement,claim))
assert.notEqual(judgmentAnswerIdentity({...a,attemptId:'attempt-2'}),judgmentAnswerIdentity(a))
const mutable=structuredClone(a), before=judgmentAnswerIdentity(mutable)
mutable.findings[0].issue='更新'
assert.notEqual(judgmentAnswerIdentity(mutable),before)
const frozen=immutableJudgment(mutable)
assert.ok(Object.isFrozen(frozen.findings[0]))
assert.throws(()=>{frozen.findings[0].issue='変更'})

class Element{
  constructor(tag){this.tag=tag;this.children=[];this.style={};this.textContent='';this.value=''}
  append(...children){this.children.push(...children)}
  replaceChildren(...children){this.children=children}
  setAttribute(){}
}
const doc={createElement:t=>new Element(t)}
function flatten(e){return [e,...e.children.flatMap(flatten)]}
let jumped=null
const view=renderAiEvidenceComparison(doc,[a,b],{session,onEvidence:ref=>jumped=ref})
const elements=flatten(view)
assert.ok(elements.some(e=>e.textContent.includes('反証の提示なし')))
const verified=flatten(renderAiEvidenceComparison(doc,[{...a,findings:[{...finding,quoteCheck:'exact_match'}]}]))
assert.ok(verified.some(e=>e.textContent.includes('引用一致')&&e.textContent.includes('意味的支持は未審査')))
elements.find(e=>e.textContent==='原文へ').onclick()
assert.equal(jumped.artifactId,'rtl')
elements.find(e=>e.textContent==='この主張を判断').onclick()
assert.ok(flatten(view).some(e=>e.textContent.includes('外部送信なし')))
const controls=flatten(view), select=controls.find(e=>e.tag==='select'), reason=controls.find(e=>e.tag==='textarea')
select.value='reject';select.onchange();reason.value='根拠不足';reason.oninput()
controls.find(e=>e.textContent==='セッションに記録').onclick()
assert.equal(session.recorded(decisionKey(a,evidenceClaims(a)[0])).decision,'reject')
const readOnlyNodes=flatten(renderAiEvidenceComparison(doc,[a,b],{onEvidence:()=>{}}))
assert.ok(!readOnlyNodes.some(e=>['textarea','select'].includes(e.tag)||e.textContent==='この主張を判断'||e.textContent.includes('外部送信なし')))
assert.ok(readOnlyNodes.some(e=>e.textContent==='原文へ'))
const staleNodes=flatten(renderAiEvidenceComparison(doc,[{...a,freshness:{state:'stale'}}],{onEvidence:()=>{}}))
assert.ok(!staleNodes.some(e=>e.textContent==='原文へ'))
const src=readFileSync(new URL('../viewer/features/ai-review/ai-judgment-evidence.mjs',import.meta.url),'utf8')
for(const forbidden of ['fetch(','XMLHttpRequest','WebSocket','sendBeacon','/api/'])assert.ok(!src.includes(forbidden))
console.log('AI judgment evidence and session decisions: PASS')
