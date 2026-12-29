import {executionStatus,verdict} from './regression-management.mjs'

export function linkedAttempts(data,ctx){
  if(!data||data.snapshotId!==ctx.snapshotId||data.profileId!==ctx.profileId)
    throw Error('実行記録の版またはプロファイルが一致しません。')
  if(data.status==='rejected')throw Error('登録済み実行の形式を確認してください。')
  if(data.status!=='ok')return []
  const targets=new Set(ctx.expected.map(cp=>ctx.patternId+'/'+cp.id))
  const matches=[]
  for(const batch of data.batches){
    for(const attempt of batch.attempts){
      if(attempt.snapshotId!==ctx.snapshotId||attempt.profileId!==ctx.profileId)continue
      const required=new Set((attempt.requiredCheckpointIds||[]).filter(id=>targets.has(id)))
      const actual=new Map()
      if(attempt.runId&&['tool','simulation','actual'].includes(attempt.provenance)){
        for(const cp of attempt.checkpoints||[]){
          if(!targets.has(cp.id))continue
          actual.set(cp.id,cp.status)
          required.add(cp.id)
        }
      }
      if(!required.size)continue
      const outcome=verdict(attempt)
      for(const id of required)matches.push({id,batch:batch.id,attempt:attempt.attemptId,
        test:attempt.testRef,seed:attempt.seed,run:attempt.runId,execution:executionStatus(attempt),
        checkpoint:actual.get(id)??'未記録',outcome,configuration:attempt})
    }
  }
  return matches
}

export function mountLinkedAttempts(host,ctx,request,session,signal,openLog){
  const node=(tag,text)=>{const e=document.createElement(tag);e.textContent=text;return e}
  const show=node('button','対応する実行結果を確認'),panel=node('section','')
  panel.setAttribute('aria-label','検証実装に対応する実行結果')
  show.disabled=!ctx.expected.length
  host.append(show,panel)
  show.onclick=async()=>{
    show.disabled=true
    panel.replaceChildren(node('p','実行記録を取得中…'))
    try{
      const query=new URLSearchParams({snapshot:ctx.snapshotId,profile:ctx.profileId})
      const response=await request('/api/v1/regression-management?'+query,{signal,headers:{'X-SAEL-Session':session||''}})
      if(!response.ok)throw Error('実行記録を取得できません。')
      const result=await response.json()
      if(signal.aborted)return
      const items=linkedAttempts(result.data??result,ctx)
      function draw(start){
        panel.replaceChildren(node('p',ctx.patternId+' · '+ctx.profileId+' · '+ctx.snapshotId),
          node('p',items.length?'対応する記録 '+items.length+' 件 · 実装の意味一致・承認は別途確認してください。':'対応する実行記録は未確認です。'))
        for(const r of items.slice(start,start+20)){
          const line=node('article','')
          line.append(node('strong',r.id+' · チェックポイント '+r.checkpoint),
            node('p',r.batch+' · '+r.test+' · seed '+(r.seed??'不明')+' · Attempt '+r.attempt+' · Run '+(r.run||'未記録')),
            node('p','実行状態 '+r.execution+' · 実行全体の判定 '+r.outcome))
          const detail=node('details',''),a=r.configuration
          detail.append(node('summary','実行条件と証跡'))
          detail.ontoggle=()=>{
            if(!detail.open||detail.childElementCount>1)return
            for(const [key,label] of Object.entries({toolVersion:'ツール版',rtlHash:'RTL',specHash:'仕様',
              verifHash:'検証環境',compileDigest:'コンパイル設定',runOptionsDigest:'実行設定',
              retryOf:'再実行元',exitCode:'終了コード',logRef:'ログ参照',waveRef:'波形参照'})){
              const value=a[key]
              detail.append(node('p',label+' · '+(['string','number'].includes(typeof value)?value:'未記録')))
            }
            if(typeof a.logRef==='string'&&openLog){
              const jump=node('button','登録ログを開く')
              jump.onclick=()=>{
                if(!openLog(a.logRef)){
                  jump.disabled=true
                  detail.append(node('p','この版の登録ログを特定できません。'))
                }
              }
              detail.append(jump)
            }
          }
          line.append(detail);panel.append(line)
        }
        if(items.length>20){
          const prev=node('button','前の実行記録'),next=node('button','次の実行記録')
          prev.disabled=!start;next.disabled=start+20>=items.length
          prev.onclick=()=>draw(start-20);next.onclick=()=>draw(start+20)
          panel.append(prev,next)
        }
      }
      draw(0)
    }catch(error){if(!signal.aborted)panel.replaceChildren(node('p',error.message))}
    finally{show.disabled=false}
  }
}
