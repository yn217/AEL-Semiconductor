// Radix switching for numeric trace rows. Values come from Core; unknown stays unknown.
export function formatNumeric(value,width,radix,fractionBits,signed){
  if(value==null||!Number.isInteger(width)||width<1||width>4096||
     (typeof value==='number'&&!Number.isSafeInteger(value)))return 'unknown'
  let v
  try{v=BigInt(value)}catch{return 'unknown'}
  const mod=1n<<BigInt(width), lo=-(mod>>1n), hi=(mod>>1n)-1n
  if(v<lo||v>=mod)return 'unknown'
  const raw=v<0n?v+mod:v
  const interpreted=raw>hi?raw-mod:raw
  if(radix==='hex')return '0x'+raw.toString(16).padStart(Math.ceil(width/4),'0')
  if(radix==='unsigned')return String(raw)
  if(radix!=='signed'&&radix!=='real')return 'unknown'
  if(typeof signed!=='boolean')return 'unknown'
  if(!signed&&v<0n)return 'unknown'
  const shown=signed?interpreted:raw
  if(radix==='signed')return String(shown)
  if(!Number.isInteger(fractionBits)||fractionBits<0||fractionBits>4096)return 'unknown'
  if(!fractionBits)return String(shown)
  const negative=shown<0n, magnitude=negative?-shown:shown
  const digits=(magnitude*5n**BigInt(fractionBits)).toString().padStart(fractionBits+1,'0')
  const whole=digits.slice(0,-fractionBits), fraction=digits.slice(-fractionBits).replace(/0+$/,'')
  return (negative?'-':'')+whole+(fraction?'.'+fraction:'')
}
export function traceRow(row,radix){
  const cols=['input','intermediate','expected','actual']
  return Object.fromEntries(cols.map(c=>[c,row[c]==null?'unknown':formatNumeric(row[c],row.width,radix,row.fractionBits,row.signed)]))
}
const text=v=>v==null||v==='unknown'?'未判定':String(v)
const widths=w=>Object.entries(w||{}).map(([k,v])=>k+':'+(Number.isInteger(v)?v+'bit':'未判定')).join(', ')||'未判定'
const typeText=t=>Object.entries(t||{}).map(([k,v])=>k+'='+text(v)).join(', ')||'未判定'
const dataTypes=d=>Object.entries(d||{}).map(([r,t])=>r+' {'+typeText(t)+'}').join(' / ')||'未判定'
const timing=(t={})=>[
  'latency '+text(t.latency)+' / II '+text(t.ii)+' / latencyKind '+text(t.latencyKind),
  'valid/ready: '+text(t.acceptEvent)+' → '+text(t.produceEvent)+' / 出力受理 '+text(t.outputAcceptEvent),
  'stall '+text(t.stallRule)+' / flush '+text(t.flushRule)+' / reset '+text(t.resetRule)+' / bubble '+text(t.bubbleRule),
  'transactionId '+text(t.transactionId)+' / mask '+text(t.maskRule)+' / tail '+text(t.tailRule)+
    ' / reduction '+text(t.reductionOrder)+' / 丸め位置 '+text(t.roundingPoint)]
export function numericRows(result,radix='signed'){
  if(!result||result.status!=='ok')return [{kind:'status',id:'status',cells:['未判定',(result&&result.reason)||'取得できません','','']}]
  const rows=[]
  for(const s of result.stages||[]){
    rows.push({kind:'stage',id:s.id,cells:[s.id,text(s.operation),widths(s.widths),'幅 '+(s.status==='resolved'?'解決':'未判定')+' / 審査 '+text(s.reviewState)]})
    const [latency,handshake,hazards,ids]=timing(s.timing)
    rows.push({kind:'timing',id:s.id+'-timing',cells:[s.id+' 時間',latency,handshake,hazards+' / '+ids]})
  }
  for(const o of result.operations||[]){
    const anchor=o.anchor&&o.anchor.id
    const source=anchor?(o.anchor.anchorKind==='sv_ast'?'RTL: ':'原文: ')+anchor:'原文: 未判定'
    rows.push({kind:'operation',id:o.id,cells:[o.id,text(o.expression),widths(o.operandWidths)+' → '+(Number.isInteger(o.resultWidth)?o.resultWidth+'bit':'未判定'),
      '参照モデル: '+text(o.referenceModelRef)+' / '+source]})
    if(o.referenceModel||Object.keys(o.intermediateDataTypes||{}).length){
      const ref=o.referenceModel
      rows.push({kind:'reference',id:o.id+'-reference',cells:[o.id+' 中間・参照',
        '中間型 '+dataTypes(o.intermediateDataTypes),
        '参照モデル版 '+text(ref&&ref.modelVersion),
        '精度 '+text(ref&&ref.precision)+' / 入力digest '+text(ref&&ref.inputDigest)]})
    }
    rows.push({kind:'datatype',id:o.id+'-type',cells:[o.id+' 型',dataTypes(o.operandDataTypes),'結果 {'+typeText(o.resultDataType)+'}','']})
    const pending=Array.isArray(o.unresolved)?o.unresolved.join(', ')||'なし':'未判定'
    const rules=(o.rules||[]).map(r=>r.name+': '+text(r.value)).join(' / ')||'未判定'
    rows.push({kind:'rule',id:o.id+'-rule',cells:[o.id+' 規則',rules,'未判定項目: '+pending,
      '審査 '+text(o.reviewState)+' / 浮動小数点 '+text(o.floatScope&&o.floatScope.status)]})
  }
  ;(result.traceRows||[]).forEach((r,i)=>{
    const t=traceRow(r,radix)
    const id=r.id||'trace'+i
    rows.push({kind:'trace',id,cells:[id,'入力 '+t.input+' / 中間 '+t.intermediate,'期待 '+t.expected,'実測 '+t.actual]})
    const width=Number.isInteger(r.width)?r.width+'bit':'幅 未判定'
    const sign=typeof r.signed==='boolean'?(r.signed?'符号付き':'符号なし'):'符号 未判定'
    const fraction=Number.isInteger(r.fractionBits)?r.fractionBits+'bit':'未判定'
    const sources=key=>typeof r.sources?.[key]?.sourceRef==='string'?r.sources[key].sourceRef:'未記録'
    rows.push({kind:'trace-format',id:id+'-format',cells:[id+' 形式',width+' / '+sign,
      '小数部 '+fraction,'表示 '+radix+' / 操作 '+text(r.operationRef)]})
    rows.push({kind:'trace-evidence',id:id+'-sources',cells:[id+' 根拠',
      '入力 '+sources('input')+' / 中間 '+sources('intermediate'),'期待 '+sources('expected'),'実測 '+sources('actual')]})
  })
  if(result.excluded)rows.push({kind:'status',id:'excluded',cells:['除外','別profile/版の記録 '+result.excluded+' 件','','']})
  if(!rows.length)rows.push({kind:'status',id:'none',cells:['記録なし','','','']})
  return rows
}
export function setupDatapathNumeric(button,{request,snapshot}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview'
  dialog.setAttribute('aria-label','データパス数値')
  dialog.innerHTML='<header><strong>データパス数値</strong><button data-close>閉じる</button></header>'+
    '<p><label>表示形式 <select data-radix aria-label="表示形式"><option value="signed">signed</option><option value="unsigned">unsigned</option><option value="hex">hex</option><option value="real">real</option></select></label></p>'+
    '<p role="status" data-status></p><div class="decision-scroll"><table><thead><tr><th>対象</th><th>式/操作</th><th>幅</th><th>状態/根拠</th></tr></thead><tbody></tbody></table></div>'+
    '<section data-source-compare hidden><strong data-source-title></strong><div style="display:flex;gap:8px"><pre data-source-left></pre><pre data-source-right></pre></div></section>'
  document.body.append(dialog)
  const $=s=>dialog.querySelector(s)
  let result=null,active=null,sourceOwner=null
  const sourceAnchor=a=>a&&typeof a.artifact==='string'&&Number.isSafeInteger(a.snapshot?.span?.startLine)&&
    Number.isSafeInteger(a.snapshot?.span?.endLine)&&a.snapshot.span.startLine>0&&a.snapshot.span.endLine>=a.snapshot.span.startLine
  async function compareSources(id){
    sourceOwner?.abort();const owner=sourceOwner=new AbortController()
    const op=result?.operations?.find(o=>o.id===id);if(!op)return
    $('[data-source-compare]').hidden=false;$('[data-source-title]').textContent=id+' 原文 / 参照モデル'
    const sides=[['[data-source-left]',op.anchor],['[data-source-right]',op.referenceModel?.anchor]]
    for(const [sel] of sides)$(sel).textContent='未判定'
    await Promise.all(sides.map(async([sel,a])=>{
      if(!sourceAnchor(a))return
      const span=a.snapshot.span, query=new URLSearchParams({snapshot:snapshot.snapshotId,profile:result.profileId,
        start:String(span.startLine),end:String(span.endLine)})
      try{
        const response=await request('/api/v1/source/'+encodeURIComponent(a.artifact)+'?'+query,{signal:owner.signal})
        if(!response.ok)throw Error('原文取得不可')
        const p=await response.json()
        if(owner.signal.aborted)return
        if(p.snapshotId!==snapshot.snapshotId||p.profileId!==result.profileId)throw Error('版またはprofile不一致')
        $(sel).textContent=a.artifact+' L'+span.startLine+'–'+span.endLine+'\n'+p.data.text
      }catch(error){if(!owner.signal.aborted)$(sel).textContent=error.message}
    }))
  }
  const render=()=>{
    const body=$('tbody')
    body.replaceChildren()
    for(const row of numericRows(result,$('[data-radix]').value)){
      const tr=document.createElement('tr')
      tr.dataset.kind=row.kind;tr.dataset.id=row.id
      for(const t of row.cells){const td=document.createElement('td');td.textContent=t;tr.append(td)}
      if(row.kind==='operation'){
        const b=document.createElement('button');b.textContent='原文比較';b.onclick=()=>compareSources(row.id)
        tr.lastElementChild.append(b)
      }
      body.append(tr)
    }
  }
  $('[data-close]').onclick=()=>dialog.close()
  dialog.addEventListener('close',()=>{sourceOwner?.abort();active?.abort();$('[data-source-compare]').hidden=true})
  $('[data-radix]').onchange=render
  const load=async()=>{
    active?.abort()
    const controller=active=new AbortController()
    $('[data-status]').textContent='取得中…'
    try{
      const response=await request('/api/datapath-numeric/'+snapshot.snapshotId,{signal:controller.signal})
      if(!response.ok)throw new Error(response.status===409?'スナップショットを再読込してください':'取得できません')
      result=await response.json()
      $('[data-status]').textContent=result.status==='ok'?'取得済み (profile '+result.profileId+')':'未判定: '+(result.reason||'')
      render()
    }catch(error){if(error.name!=='AbortError'){result=null;$('[data-status]').textContent=error.message;render()}}
  }
  button.onclick=()=>{dialog.showModal();load()}
}
