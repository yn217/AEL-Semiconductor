export function verificationAspectEvidence(context, aspect, limit=12) {
  const pre=Array.isArray(context.preconditions)?context.preconditions:[]
  const stim=Array.isArray(context.stimulus)?context.stimulus:[]
  const expected=Array.isArray(context.expected)?context.expected:[]
  const cap=Math.max(1,Math.min(50,Number.isInteger(limit)?limit:12))
  const facts=[];let count=0
  const add=(label,value)=>{if(value!==undefined&&value!==null&&value!==''){count++;
    if(facts.length<cap)facts.push(label+' · '+(typeof value==='object'?JSON.stringify(value):value))}}
  switch(aspect) {
    case 'precondition':
      for(const p of pre)add(p.id,p.text)
      break
    case 'stimulus':
      for(const s of stim)add(s.id,[s.event,s.action,s.repeat!=null?'repeat='+s.repeat:null].filter(Boolean).join(' / '))
      break
    case 'observation':
      for(const c of expected)add(c.id,Array.isArray(c.observables)?c.observables.join(', '):null)
      break
    case 'sample_phase':
      for(const c of expected)add(c.id,c.samplePhase??c.timing)
      break
    case 'latency':
      // A sampling time alone does not specify an allowed latency.
      for(const c of expected)add(c.id,c.latency??c.latencyBounds)
      break
    case 'oracle':
      for(const c of expected)add(c.id,c.expected)
      break
    case 'handshake':
      for(const c of expected)if(c.stimulusRef)add(c.id,'stimulusRef='+c.stimulusRef)
      break
    case 'reset':
    case 'timeout':
    case 'termination':
    case 'comparison_mask':
    case 'unknown_values':
    case 'transaction_id': {
      const field={reset:'reset',timeout:'timeout',termination:'termination',
        comparison_mask:'comparisonMask',unknown_values:'unknownPolicy',transaction_id:'transactionId'}[aspect]
      const display=value=>typeof value==='object'?JSON.stringify(value):value
      for(const c of expected)if(c[field]!=null)add(c.id,display(c[field]))
      break
    }
  }
  if(count>cap)facts.push('ほか '+(count-cap)+' 件')
  return facts
}

// Syntax excerpts remain candidates. No execution counts are inferred from a property.
export function svaAspectEvidence(property,aspect){
  const fields={
    sample_phase:['clock'],reset:['disable'],vacuity:['antecedent','disable'],
    handshake:['antecedent','consequent'],oracle:['consequent','expression'],
    latency:['implication','temporal'],ordering:['implication','temporal'],
    stimulus:['antecedent'],precondition:['antecedent','disable']
  }[aspect]||[]
  function parts(c,prefix='',skipExpression=false){
    return fields.flatMap(key=>{
      if(key==='expression'&&skipExpression)return []
      const value=c?.[key],label=prefix+key
      if(key==='temporal')return Array.isArray(value)?value.filter(v=>v?.span&&typeof v.text==='string')
        .map(v=>({label:prefix+(v.kind||key),text:v.text,span:v.span})):[]
      if(typeof value==='string')return [{label,text:value}]
      return value?.span?[{label,text:value.text,span:value.span}]:[]
    })
  }
  const ref=property?.referencedProperty
  return [...parts(property?.components,'',!!property?.reference),
    ...(ref?parts(ref.components,ref.name+' · '):[])]
}

// Parsed source rows are immutable for the lifetime of their source hash.
// Reuse aspect projections while the reviewer switches comparison items.
const uvmLeadCache=new WeakMap()
const siteHints={
  actual_copy:['期待値が実測値を直接参照する可能性 · 循環判定の疑い。信号の出所を確認',['oracle','observation']],
  actual_dependency:['期待値が DUT または実測値に依存する可能性。仕様由来の入力か確認',['oracle','observation']],
  prediction:['期待値の生成候補。参照モデルの入力と仕様上の期待値を照合',['oracle','stimulus']],
  comparison:['比較候補。比較対象、マスク、失敗時の報告経路を確認',['oracle','observation','unknown_values','comparison_mask']],
  identity:['取引 ID の取得・照合候補。順序違い、重複、取り違えを確認',['transaction_id','ordering','oracle','unknown_values']],
  pending:['キュー操作候補。終了時の未比較件数と取り出し順を確認',['termination','ordering','oracle']]
}
function reviewHint(site,aspect){
  const hint=siteHints[site.kind]
  if(!hint||!hint[1].includes(aspect))return null
  let note=hint[0]
  if(aspect==='unknown_values'){
    if(['===','!=='].includes(site.operator))note='ケース等価比較。X/Z 同士の一致が仕様上許されるか確認'
    else if(['==?','!=?'].includes(site.operator))note='ワイルドカード比較。右辺の X/Z による比較除外を確認'
    else if(['==','!='].includes(site.operator))note='論理等価比較。比較結果が X になる場合の失敗処理を確認'
  }
  return {span:site.span,text:site.text,kind:site.kind,note}
}
// Select syntactic review leads only. Calls cannot prove runtime delivery.
export function uvmAspectEvidence(rows,aspect){
  let cached=uvmLeadCache.get(rows)
  if(!cached){cached=new Map();uvmLeadCache.set(rows,cached)}
  if(cached.has(aspect))return cached.get(aspect)
  let roles=cached.get('__roles')
  if(!roles){
    roles=new Map()
    for(const row of rows)if(row.kind==='class'&&row.role)
      roles.set([row.scope,row.name].filter(Boolean).join('.'),row.role)
    cached.set('__roles',roles)
  }
  function ownerRole(scope){
    let name=scope||''
    while(name){
      if(roles.has(name))return roles.get(name)
      const dot=name.lastIndexOf('.')
      if(dot<0)break
      name=name.slice(0,dot)
    }
    return null
  }
  const leads=[],sites=[],warnings=[]
  for(const row of rows){
    if(!row.span)continue
    for(const site of row.reviewSites||[]){
      const lead=reviewHint(site,aspect)
      if(!lead)continue
      if(site.kind==='actual_copy'||site.kind==='actual_dependency')warnings.push(lead)
      else sites.push(lead)
    }
    const name=(row.name||'').split(/\.|::/).at(-1)
    let aspects=[],note=''
    if(row.kind==='coverpoint'){
      aspects=['observation','sample_phase']
      note='観測式。bin のヒットや期待値の一致は未確認'
    }else if(['config','factory','registration'].includes(row.category)){
      aspects=['configuration']
      note='構成候補。実行時の設定値と override の適用先は未確認'
    }else if(row.category==='sequence'){
      aspects=['stimulus','ordering','handshake']
      note='シーケンスの受け渡し。DUT の駆動・受理は未確認'
    }else if(row.category==='analysis'){
      aspects=['observation','configuration']
      note='接続・転送候補。受信先と比較の実行は未確認'
    }else if(row.category==='inline_constraint'){
      aspects=['constraint','stimulus']
      note='インライン制約付きのランダム化要求。制約の充足と生成値は未確認'
    }else if(row.kind==='call'&&['constraint_mode','rand_mode'].includes(name)){
      aspects=['constraint','configuration']
      const target=name==='constraint_mode'?'制約ブロック':'乱数変数'
      const args=(row.callArguments||'').replace(/\s/g,'')
      const mode=args==='()'?'状態照会':args==='(0)'?'無効化要求':args==='(1)'?'有効化要求':'設定値未解決'
      note=target+'の'+mode+'。対象と実行時の有効状態は未確認'
    }else if(row.kind==='call'&&name==='randomize'){
      aspects=['constraint','stimulus']
      note='ランダム化要求。制約の充足と戻り値は未確認'
    }else if(row.kind==='call'&&['raise_objection','drop_objection','set_drain_time'].includes(name)){
      aspects=['termination']
      note='終了制御。未比較トランザクションの有無は未確認'
    }
    const role=ownerRole(row.scope)
    if(role==='uvm_driver'&&row.kind==='call'&&['get_next_item','item_done'].includes(name)){
      aspects=[...aspects,'handshake','stimulus']
      note='Driver の項目受渡し候補。DUT への駆動と受理は実行証跡で確認'
    }else if(role==='uvm_monitor'&&row.kind==='call'&&name==='write'){
      aspects=[...aspects,'observation','sample_phase','handshake']
      note='Monitor の転送候補。実際のサンプル時点と接続先は未確認'
    }else if(role==='uvm_scoreboard'&&['task','function'].includes(row.kind)&&name!=='new'){
      const lower=name.toLowerCase()
      if(/compare|check|scoreboard|match/.test(lower)||name==='write'){
        aspects=[...aspects,'oracle','observation']
        note='Scoreboard の比較入口候補。期待値と実測値の比較実行は未確認'
      }
      if(/predict|expected|reference/.test(lower)){
        aspects=[...aspects,'oracle','stimulus']
        note='Scoreboard の期待値生成候補。仕様由来の期待値との一致は未確認'
      }
    }
    if(aspects.includes(aspect))leads.push({span:row.span,note,
      text:[row.scope,row.name+(row.callArguments||row.arguments||'')].filter(Boolean).join(' · ')})
  }
  const result=[...warnings,...sites,...leads]
  cached.set(aspect,result)
  return result
}
