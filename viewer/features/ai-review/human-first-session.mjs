/** Human-first judgments remain separate from AI answers and source edits. */
export function createHumanFirstSession(){
  const entries=new Map()
  const entry=scope=>{
    if(!entries.has(scope))entries.set(scope,{draft:'',initial:null,followups:new Map(),followupDrafts:new Map()})
    return entries.get(scope)
  }
  return {
    read(scope){
      const e=entry(scope)
      return {draft:e.draft,initial:e.initial?{...e.initial}:null}
    },
    edit(scope,value){entry(scope).draft=String(value).slice(0,4000)},
    recordInitial(scope){
      const e=entry(scope), judgment=e.draft.trim()
      if(!judgment)throw Error('初期判断を入力してください。')
      if(e.initial)throw Error('初期判断は記録済みです。')
      e.initial={judgment,recordedAt:new Date().toISOString()}
      return {...e.initial}
    },
    editFollowup(scope,answerId,value){entry(scope).followupDrafts.set(answerId,String(value).slice(0,4000))},
    followupDraft(scope,answerId){const e=entry(scope);return e.followupDrafts.get(answerId)??e.followups.get(answerId)?.judgment??''},
    recordFollowup(scope,answerId,judgment){
      const e=entry(scope)
      if(!e.initial||!answerId||!String(judgment).trim())throw Error('初期判断と回答を確認してください。')
      const record={judgment:String(judgment).trim().slice(0,4000),recordedAt:new Date().toISOString()}
      e.followups.set(answerId,record);e.followupDrafts.delete(answerId)
      return {...record}
    },
    followup(scope,answerId){const r=entry(scope).followups.get(answerId);return r?{...r}:null},
    clear(){entries.clear()}
  }
}
