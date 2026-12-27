// Tracks which ordinal range of a decision table has been evaluated.
// Updates carry the run id they were issued for; late responses from an
// earlier run or after a stop are ignored so they cannot overwrite state.
export function createEvaluationRun(){
  let runId=0,state=null
  const snapshot=()=>state&&{
    runId:state.runId,total:state.total,start:state.start,evaluatedEnd:state.end,
    status:state.status,evaluated:state.end-state.start,unevaluated:state.total-(state.end-state.start),
    log:[...state.log],
  }
  return {
    begin(total,start=0n){
      total=BigInt(total);start=BigInt(start)
      if(start<0n||start>total)throw RangeError('Invalid evaluation range')
      state={runId:++runId,total,start,end:start,status:start===total?'complete':'running',log:[]}
      state.log.push('begin '+state.total)
      return state.runId
    },
    record(id,end){
      if(!state||id!==state.runId||state.status!=='running'){
        state&&state.log.push('ignored record '+end+' (run '+id+')');return false
      }
      const next=BigInt(end)
      if(next<state.end||next>state.total){state.log.push('rejected record '+end);return false}
      state.end=next;state.log.push('record '+next)
      if(next===state.total)state.status='complete'
      return true
    },
    stop(id){
      if(!state||id!==state.runId||state.status!=='running')return false
      state.status='stopped';state.log.push('stop '+state.end);return true
    },
    finish(id){
      if(!state||id!==state.runId||state.status!=='running')return false
      state.status='capped';state.log.push('cap '+state.end);return true
    },
    snapshot,
  }
}

export function describeEvaluation(snap){
  if(!snap)return ''
  const head='対象 '+snap.total+' 件'
  const done=snap.evaluated>0n?'評価済み '+(snap.start+1n)+'–'+snap.evaluatedEnd:'評価済み なし'
  const ranges=[]
  if(snap.start>0n)ranges.push('1–'+snap.start)
  if(snap.evaluatedEnd<snap.total)ranges.push((snap.evaluatedEnd+1n)+'–'+snap.total)
  const rest=ranges.length?'未評価 '+ranges.join('、'):'未評価 なし'
  const label=snap.status==='running'?'評価中':snap.status==='stopped'?'中断（残りは未評価。PASS・仕様欠落ではありません）':
    snap.status==='capped'?'上限到達で部分評価（残りは未評価。PASS・仕様欠落ではありません）':
    snap.unevaluated>0n?'範囲の評価完了':'評価完了'
  return head+' · '+done+' · '+rest+' · '+label
}
