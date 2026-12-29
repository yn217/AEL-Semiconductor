// Compare recorded fields only. Equality here does not establish semantic equivalence.
function fields(pattern){
  const steps=pattern.stimulus||[]
  const positions=new Map(steps.map((s,i)=>[s.id,i]))
  return {
    method:pattern.method??null,
    profiles:[...(pattern.profiles||[])].sort(),
    requirements:[...(pattern.requirements||[])].sort(),
    viewpoints:[...(pattern.viewpoints||[])].sort(),
    preconditions:(pattern.preconditions||[]).map(p=>p.text??null),
    stimulus:steps.map(s=>[s.event??null,s.action??null,s.repeat??null]),
    expected:(pattern.expected||[]).map(c=>[
      positions.has(c.stimulusRef)?positions.get(c.stimulusRef):['unresolved',c.stimulusRef??null],
      c.timing??null,c.expected??null]),
    checkpoints:(pattern.expected||[]).map(c=>({
      stimulus:positions.has(c.stimulusRef)?positions.get(c.stimulusRef):null,
      timing:c.timing??null,expected:c.expected??null,
      observables:[...(c.observables||[])].sort(),
      obligations:[...(c.obligationRefs||[])].sort()})),
    observables:(pattern.expected||[]).map(c=>c.observables||[]),
    obligations:(pattern.expected||[]).map(c=>[...(c.obligationRefs||[])].sort()),
  }
}

export function comparePatterns(left,right){
  const a=fields(left),b=fields(right)
  return Object.keys(a).map(field=>({field,equal:JSON.stringify(a[field])===JSON.stringify(b[field]),
    known:fieldKnown(field,a[field])&&fieldKnown(field,b[field]),
    left:a[field],right:b[field]}))
}

function fieldKnown(field,value){
  const text=v=>typeof v==='string'&&!!v.trim()&&!/^(tbd|tbc|todo|未定|未確定|未判定)$/i.test(v.trim())
  if(field==='method')return text(value)
  if(!Array.isArray(value)||!value.length)return false
  if(field==='checkpoints')return value.every(c=>c.stimulus!==null&&text(c.timing)&&text(c.expected)
    &&c.observables.length>0&&c.obligations.length>0)
  if(field==='expected')return value.every(([ref,timing,expected])=>Number.isInteger(ref)&&text(timing)&&text(expected))
  if(field==='stimulus')return value.every(([event,action,repeat])=>text(event)&&text(action)&&Number.isInteger(repeat)&&repeat>0)
  return value.every(v=>Array.isArray(v)?v.length>0&&v.every(text):text(v))
}

export function relatedPatternCandidates(draft,patterns,limit=20){
  const refs=new Set((draft.expected||[]).flatMap(c=>c.obligationRefs||[]))
  const stimulus=JSON.stringify(fields(draft).stimulus)
  const hasStimulus=(draft.stimulus||[]).length>0
  return patterns.filter(p=>p.id!==draft.id&&((p.expected||[]).some(c=>
    (c.obligationRefs||[]).some(id=>refs.has(id)))||
    (hasStimulus&&JSON.stringify(fields(p).stimulus)===stimulus)))
    .slice(0,limit)
    .map(pattern=>({pattern,comparison:comparePatterns(draft,pattern)}))
}

// Comparisons use the Core's recorded signatures. A matching text field alone
// never establishes equivalence or authorizes a merge.
export function setupEquivalenceWorkbench(button,{snapshot,request=fetch,openAnchor}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview'
  dialog.innerHTML='<header><strong>検証パタン同値判定</strong><button data-close>閉じる</button></header>'+
    '<label>パタン検索 <input data-search type="search"></label> <button data-find>検索</button> '+
    '<button data-more>候補を追加</button><datalist data-list></datalist>'+
    '<div><label>左 <input data-left></label> <label>右 <input data-right></label> '+
    '<button data-compare>比較</button></div><p role="status"></p><div data-result></div>'
  document.body.append(dialog)
  const $=s=>dialog.querySelector(s), list=$('[data-list]'), status=$('[role=status]'), result=$('[data-result]')
  const left=$('[data-left]'),right=$('[data-right]')
  left.setAttribute('list','verification-equivalence-patterns')
  right.setAttribute('list','verification-equivalence-patterns')
  list.id='verification-equivalence-patterns'
  let offset=0,search='',next=null,ticket=0
  async function read(extra){
    const ctx=snapshot(),q=new URLSearchParams({snapshot:ctx.snapshotId,...extra})
    const response=await request('/api/v1/verification-equivalence-view?'+q,{headers:{'X-SAEL-Session':ctx.session||''}})
    if(!response.ok)throw Error('比較対象を取得できません。')
    const body=await response.json()
    if(body.snapshotId!==ctx.snapshotId||body.profileId!==ctx.profileId||snapshot().snapshotId!==ctx.snapshotId)
      throw Error('表示版が変更されました。')
    return body.data
  }
  async function find(append=false){
    const id=++ticket
    status.textContent='取得中…'
    if(!append){offset=0;search=$('[data-search]').value;list.replaceChildren()}
    try{
      const data=await read({search,offset:String(offset)})
      if(id!==ticket||!dialog.open)return
      for(const p of data.patterns){const o=document.createElement('option');o.value=p.id;o.label=p.title;list.append(o)}
      next=data.nextOffset;$('[data-more]').disabled=next===null
      if(!left.value&&data.patterns[0])left.value=data.patterns[0].id
      if(!right.value&&data.patterns[1])right.value=data.patterns[1].id
      status.textContent=data.total+' 件のパタン候補'
    }catch(error){if(id===ticket)status.textContent=error.message}
  }
  async function compare(){
    const id=++ticket
    if(!left.value||!right.value||left.value===right.value){status.textContent='異なる二つのパタンを指定してください。';return}
    status.textContent='比較中…'
    try{
      const data=await read({left:left.value,right:right.value})
      if(id!==ticket||!dialog.open)return
      result.replaceChildren()
      const heading=document.createElement('p')
      heading.textContent=data.comparison.classification+' · '+data.comparison.rationale+
        ' · 承認前の候補です。統合は実行しません。'
      result.append(heading)
      const columns=document.createElement('div')
      columns.style.cssText='display:grid;grid-template-columns:repeat(auto-fit,minmax(min(24rem,100%),1fr));gap:1rem'
      for(const side of ['left','right']){
        const part=data[side],section=document.createElement('section'),title=document.createElement('h3')
        title.textContent=part.id+' · '+part.record.title
        const text=document.createElement('pre');text.textContent=JSON.stringify({
          preconditions:part.record.preconditions,stimulus:part.record.stimulus,expected:part.record.expected,
          profiles:part.record.profiles,method:part.record.method},null,2)
        section.append(title,text)
        for(const anchor of part.anchors){const b=document.createElement('button');b.textContent=anchor
          b.onclick=()=>{dialog.close();openAnchor(anchor)};section.append(b)}
        columns.append(section)
      }
      const detail=document.createElement('pre')
      detail.textContent=JSON.stringify(data.comparison,null,2)
      result.append(columns,detail)
      status.textContent='比較結果 · 署名候補に基づく判定'
    }catch(error){if(id===ticket)status.textContent=error.message}
  }
  $('[data-close]').onclick=()=>dialog.close()
  $('[data-find]').onclick=()=>void find()
  $('[data-more]').onclick=()=>{if(next!==null){offset=next;void find(true)}}
  $('[data-compare]').onclick=()=>void compare()
  dialog.onclose=()=>{ticket++;result.replaceChildren()}
  button.onclick=()=>{left.value='';right.value='';$('[data-search]').value='';dialog.showModal();void find()}
  return dialog
}
