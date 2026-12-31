// Compares imported AI answers within a verified source scope when available. Different scopes
// are listed as separate groups; no majority vote or approval is derived.
const spanKey=f=>JSON.stringify([f.artifactId,f.span?.startLine,f.span?.startColumn,f.span?.endLine,f.span?.endColumn])

export function judgmentScopeKey(result,index){
  const sourceScope=typeof result?.sourceScopeDigest==='string'&&result.sourceScopeDigest.trim()
  const inputScope=typeof result?.inputDigest==='string'&&result.inputDigest.trim()
  // An absent digest cannot establish a shared input scope.
  if(!sourceScope&&!inputScope)return 'invalid:'+index
  const scope=[result?.snapshotId,result?.profileId,result?.requirementId,result?.targetId,
    sourceScope?'source:'+sourceScope:'answer:'+inputScope]
  return scope.every(v=>typeof v==='string'&&v.trim())?JSON.stringify([...scope,result?.instanceId??null,result?.questionId??null]):'invalid:'+index
}

const scopeFields=['snapshotId','profileId','requirementId','targetId','sourceScopeDigest','instanceId','questionId']

export function compareJudgments(results){
  const groups=new Map()
  for(const [index,result] of results.entries()){
    const key=judgmentScopeKey(result,index)
    if(!groups.has(key))groups.set(key,[])
    groups.get(key).push(result||{})
  }
  const inputs=[...groups.entries()].map(([key,group])=>group.length===1?{inputDigest:group[0].inputDigest,models:[group[0].modelId],
    conclusion:key.startsWith('invalid:')?'unknown':'single',evidence:[]}:compareGroup(group))
  const representatives=[...groups.values()].map(group=>group[0])
  const differs=scopeFields.filter(field=>new Set(representatives.map(r=>r[field]??null)).size>1)
  if(representatives.every(r=>!r.sourceScopeDigest)&&new Set(representatives.map(r=>r.inputDigest??null)).size>1)differs.unshift('inputDigest')
  return {groups:inputs,inputDiffers:inputs.length>1,differs}
}

function compareGroup(group){
  const definite=group.map(r=>r.verdict).filter(v=>v==='supported'||v==='contradicted')
  const hasUnknown=definite.length<group.length
  const disagreement=new Set(definite).size>1
  const conclusion=disagreement?'disagree':hasUnknown?'unknown':'agree'
  const byEvidence=new Map()
  let unlocated=0
  group.forEach((result,index)=>{
    for(const finding of result.findings||[]){
      const span=finding?.span
      const located=finding?.artifactId&&['startLine','startColumn','endLine','endColumn'].every(k=>Number.isInteger(span?.[k])&&span[k]>0)&&
        (span.endLine>span.startLine||(span.endLine===span.startLine&&span.endColumn>=span.startColumn))
      const verified=located&&(result.citations?.citations||[]).some(c=>c.status==='exact_match'&&
        c.artifactId===finding.artifactId&&spanKey(c)===spanKey(finding))
      if(!verified){unlocated++;continue}
      const key=spanKey(finding)
      if(!byEvidence.has(key))byEvidence.set(key,{artifactId:finding.artifactId,span:finding.span,models:new Set(),findings:[]})
      byEvidence.get(key).models.add(index)
      byEvidence.get(key).findings.push({model:result.modelId,category:finding.category,severity:finding.severity,
        issue:finding.issue,impact:finding.impact})
    }
  })
  const evidence=[...byEvidence.values()].map(e=>({artifactId:e.artifactId,span:e.span,
    models:[...e.models].map(i=>group[i].modelId),shared:e.models.size===group.length,findings:e.findings}))
  const models=group.map(r=>typeof r.modelId==='string'&&r.modelId.trim()?r.modelId:null)
  const duplicateModels=models.filter((m,i)=>m&&models.indexOf(m)!==i)
  const answers=group.map((r,i)=>({modelId:models[i],answerDigest:r.answerDigest??r.inputDigest??null,verdict:r.verdict}))
  return {inputDigest:group[0].inputDigest,sourceScopeDigest:group[0].sourceScopeDigest??null,
    answerDigests:group.map(r=>r.inputDigest),independence:"UNKNOWN",models:group.map(r=>r.modelId),
    answers,duplicateModels,hasUnknown,disagreement,
    verdicts:Object.fromEntries(group.filter((r,i)=>models[i]&&!duplicateModels.includes(models[i])).map(r=>[r.modelId,r.verdict])),
    conclusion,evidence,unlocated}
}

export const conclusionLabel={agree:'結論一致（正解の保証ではない）',disagree:'結論不一致',unknown:'未知（判断材料不足を含む）',
  single:'比較対象なし（回答1件）'}
