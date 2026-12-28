const OFFSETS={'|->':0,'|=>':1}
const HAS_TEMPORAL=(row,span)=>(row.components?.temporal||[]).some(t=>
  t.span.startLine>=span.startLine&&t.span.endLine<=span.endLine&&t.kind!=='InvocationExpression')

export function expectedTiming(row){
  const analysis=row?.timingAnalysis
  if(analysis){
    const relation=analysis.relation
    if(analysis.status!=='determined'||!relation||relation.antecedentShape!=='single_cycle_syntax')
      return {status:'unknown',offset:null,reason:analysis.reason||'sequence終端または時点が未確定'}
    return {status:'derived',offset:relation.consequentEdgeOffset,basis:'単一cycle前件',
      label:relation.consequentEdgeOffset===0?'同じ sample edge':'次の sample edge'}
  }
  const c=row?.components||{}
  if(!c.implication)return {status:'unknown',offset:null,reason:'含意演算子なし'}
  if(!(c.implication in OFFSETS))return {status:'unknown',offset:null,reason:'非対応の演算子 '+c.implication}
  if(!c.antecedent||!c.consequent)return {status:'unknown',offset:null,reason:'前件または後件が不明'}
  if(c.antecedent.truncated||HAS_TEMPORAL(row,c.antecedent.span))
    return {status:'unknown',offset:null,reason:'sequence前件は終端基準。終端時点は未判定'}
  if(c.consequent.truncated||HAS_TEMPORAL(row,c.consequent.span))
    return {status:'unknown',offset:null,reason:'sequence後件の成立時点は未判定'}
  return {status:'derived',offset:OFFSETS[c.implication],basis:'単一cycle前件',
    label:c.implication==='|->'?'同じ sample edge':'次の sample edge'}
}

const KINDS=['assert','assume','cover']

export function attemptState(summary){
  const base=attemptStateCore(summary)
  if(!summary)return base
  const kind=KINDS.includes(summary.kind)?summary.kind:null
  let result=base
  if(kind==='assume'&&base.state==='failed')result={state:'constraint-violated',label:'制約違反あり'}
  if(kind==='cover'&&base.state==='nonvacuous-pass')result={state:'covered',label:'カバー成立あり'}
  return {...result,kind,label:(kind?'['+kind+'] ':'[種別不明] ')+result.label}
}

export function panelModel(row,summary){
  const exp=expectedTiming(row),act=attemptState(summary)
  return {
    expected:{status:exp.status,offset:exp.offset,
      text:exp.status==='derived'?'期待: '+exp.label+'（構文上の期待。実測ではない）':'未判定: '+exp.reason},
    measured:{state:act.state,text:'実測: '+act.label,
      series:summary?.demo!==true&&summary?.status!=='not_run'&&Array.isArray(summary?.attempts)?summary.attempts.filter(a=>Number.isFinite(a?.time)):[]},
  }
}

function attemptStateCore(summary){
  if(!summary)return {state:'unavailable',label:'証跡なし'}
  if(summary.demo===true)return {state:'excluded-demo',label:'DEMO証跡（実結果に数えない）'}
  if(summary.status==='not_run')return {state:'unavailable',label:'未実行（実結果に数えない）'}
  const n=k=>Number.isSafeInteger(summary[k])&&summary[k]>=0?summary[k]:null
  const counts=['attemptCount','nonvacuousPassCount','vacuousCount','failCount','disabledCount','pendingCount']
  if(counts.some(key=>summary[key]!=null&&n(key)===null))return {state:'unknown',label:'統計値が不正'}
  if(n('attemptCount')===null)return {state:'unknown',label:'統計不明'}
  if(n('failCount'))return {state:'failed',label:'失敗あり'}
  if(n('pendingCount'))return {state:'pending',label:'未完'}
  if(n('attemptCount')===0)return {state:'no-attempt',label:'attempt 0（成功ではない）'}
  if(n('nonvacuousPassCount')===null||n('vacuousCount')===null)return {state:'unknown',label:'統計不明'}
  if(summary.nonvacuousPassCount>0)return {state:'nonvacuous-pass',label:'非空虚な成功あり'}
  if(n('disabledCount'))return {state:'disabled',label:'disabled のみ'}
  if(summary.vacuousCount>0)return {state:'vacuous-only',label:'空虚成功のみ（検証済みではない）'}
  return {state:'unknown',label:'統計不明'}
}

const COMPONENTS=['property','clock','disable','antecedent','consequent','target','instantiation']
const reject=kind=>({rejected:kind})

export function createSelection({snapshotId,profileId}){
  let state={snapshotId,profileId,sourceTime:null,component:null,spans:[],instanceRef:null,attemptRef:null}
  return {
    get state(){return state},
    selectComponent(row,key){
      if(!COMPONENTS.includes(key))throw Error('未対応の要素: '+key)
      const part=key==='property'?{span:row.span}:row.components?.[key]
      state={...state,component:key,spans:part?[part.span]:[],attemptRef:null,sourceTime:null}
      return state
    },
    selectInstance(instance){
      if(instance.profileId!==profileId)return reject('profile')
      if(instance.snapshotId!=null&&instance.snapshotId!==snapshotId)return reject('snapshot')
      state={...state,instanceRef:instance.instanceRef,attemptRef:null,sourceTime:null};return state
    },
    selectAttempt(evidence){
      if(evidence.demo===true||evidence.status==='not_run')return reject('execution')
      if(evidence.snapshotId!==snapshotId)return reject('snapshot')
      if(evidence.profileId!==profileId)return reject('profile')
      if(!state.instanceRef||evidence.assertionInstanceRef!==state.instanceRef)return reject('instance')
      state={...state,attemptRef:evidence.attemptRef,sourceTime:evidence.time??null};return state
    },
  }
}
