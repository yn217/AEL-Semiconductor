// Read-only, versioned list of AI questions and designer answers. Not chat history, not an approval.
const STATES={open:'回答待ち',held:'保留',awaiting_reevaluation:'回答後の再評価待ち',reevaluated:'再評価済み'}
const VERDICTS={supported:'現入力で支持',contradicted:'反証候補',insufficient:'判断材料不足'}

export function questionRows(items){
  return (Array.isArray(items)?items:[]).map(q=>({
    questionId:String(q?.questionId??''),
    version:Number.isInteger(q?.version)?q.version:null,
    state:STATES[q?.state]||'未知の状態',
    requirementId:String(q?.requirementId??''),
    snapshotId:String(q?.snapshotId??''),profileId:String(q?.profileId??''),
    question:String(q?.question??''),
    targetRefs:Array.isArray(q?.targetRefs)?q.targetRefs.map(String):[],
    answer:q?.designerAnswer?{author:String(q.designerAnswer.author??''),text:String(q.designerAnswer.text??''),version:q.designerAnswer.version}:null,
    reevaluation:q?.reevaluation?{verdict:VERDICTS[q.reevaluation.verdict]||'未判定',model:'自己申告 '+String(q.reevaluation.modelId??'不明'),answerVersion:q.reevaluation.answerVersion}:null,
    stale:q?.stale===true
  }))
}

export function renderQuestionList(doc,items){
  const make=(tag,text)=>{const e=doc.createElement(tag);if(text!==undefined)e.textContent=text;return e}
  const root=make('section');root.setAttribute('aria-label','AI質問と回答')
  const rows=questionRows(items)
  if(!rows.length)root.append(make('p','AI質問はありません。'))
  for(const r of rows){
    const card=make('article')
    card.append(make('strong',r.requirementId+' · '+r.state+' · 版 '+(r.version??'不明')),make('p',r.question))
    if(r.questionId)card.append(make('small',r.questionId+' · snapshot '+(r.snapshotId||'不明')+' · profile '+(r.profileId||'不明')))
    if(r.targetRefs.length)card.append(make('small','対象 · '+r.targetRefs.join(', ')))
    if(r.answer)card.append(make('p','設計者回答（'+r.answer.author+'）· '+r.answer.text+(r.answer.version?' · 版 '+r.answer.version:'')))
    if(r.reevaluation)card.append(make('small','再評価 · '+r.reevaluation.verdict+' · '+r.reevaluation.model+
      (r.reevaluation.answerVersion?' · 回答版 '+r.reevaluation.answerVersion:'')))
    if(r.stale)card.append(make('small','入力版またはプロファイルが現在と異なります'))
    root.append(card)
  }
  return root
}
