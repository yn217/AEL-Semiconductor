// Compares imported AI answers only within one input digest. Different inputs
// are listed as separate groups; no majority vote or approval is derived.
const spanKey=f=>[f.artifactId,f.span?.startLine,f.span?.startColumn,f.span?.endLine,f.span?.endColumn].join(':')

export function compareJudgments(results){
  const groups=new Map()
  for(const result of results){
    const key=[result.snapshotId,result.profileId,result.requirementId,result.targetId,result.inputDigest].join('/')
    if(!groups.has(key))groups.set(key,[])
    groups.get(key).push(result)
  }
  const inputs=[...groups.values()].map(group=>group.length===1?{inputDigest:group[0].inputDigest,models:[group[0].modelId],
    conclusion:'single',evidence:[]}:compareGroup(group))
  return {groups:inputs,inputDiffers:inputs.length>1}
}

function compareGroup(group){
  const definite=group.map(r=>r.verdict).filter(v=>v==='supported'||v==='contradicted')
  let conclusion
  if(definite.length<group.length)conclusion='unknown'
  else conclusion=new Set(definite).size===1?'agree':'disagree'
  const byEvidence=new Map()
  group.forEach((result,index)=>{
    for(const finding of result.findings||[]){
      const key=spanKey(finding)
      if(!byEvidence.has(key))byEvidence.set(key,{artifactId:finding.artifactId,span:finding.span,models:new Set(),findings:[]})
      byEvidence.get(key).models.add(index)
      byEvidence.get(key).findings.push({model:result.modelId,category:finding.category,severity:finding.severity,
        issue:finding.issue,impact:finding.impact})
    }
  })
  const evidence=[...byEvidence.values()].map(e=>({artifactId:e.artifactId,span:e.span,
    models:[...e.models].map(i=>group[i].modelId),shared:e.models.size===group.length,findings:e.findings}))
  return {inputDigest:group[0].inputDigest,models:group.map(r=>r.modelId),
    verdicts:Object.fromEntries(group.map(r=>[r.modelId,r.verdict])),conclusion,evidence}
}

export const conclusionLabel={agree:'結論一致（正解の保証ではない）',disagree:'結論不一致',unknown:'未知（判断材料不足を含む）',
  single:'比較対象なし（回答1件）'}
