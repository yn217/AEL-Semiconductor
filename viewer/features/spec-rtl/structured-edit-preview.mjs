// A manually authored sidecar is rendered only after an explicit preview and insertion.
export const valueKinds=['blank','undefined','dont_care','value','not_applicable']
const fields={
  REQ:[['id','要求 ID'],['title','タイトル'],['scope','適用範囲'],['condition','条件'],['effect','効果'],
    ['exception','例外'],['priority','優先順位'],['timing','時間・観測相'],['width','数値・単位・幅'],
    ['reference','参照'],['open','未決事項'],['evidence','根拠']],
  ACCEPT:[['id','受入 ID'],['title','タイトル'],['scope','適用範囲'],['condition','条件'],['expected','期待値'],
    ['exception','例外'],['timing','時間・観測相'],['width','数値・単位・幅'],['reference','参照'],
    ['open','未決事項'],['evidence','根拠']]
}
const labels={blank:'空欄',undefined:'未定義',dont_care:"don't care",value:'値',not_applicable:'対象外'}

export function structuredPreview(kind,values){
  if(!fields[kind])throw Error('要求種別を選択してください')
  const lines=['### '+kind]
  for(const [key,label] of fields[kind]){
    const entry=values[key]||{kind:'blank'}
    if(!valueKinds.includes(entry.kind))throw Error('値の状態が不正です')
    if(entry.kind==='value'&&typeof entry.value!=='string')throw Error('値を入力してください')
    lines.push('- '+label+' · '+labels[entry.kind]+(entry.kind==='value'?' · '+entry.value:''))
  }
  return lines.join('\n')
}

export function mountStructuredPreview(doc,parent,state,onInsert){
  const section=doc.createElement('details'), summary=doc.createElement('summary')
  summary.textContent='構造化メモから Markdown を作成'
  section.append(summary);parent.append(section)
  state.kind??='REQ';state.values??={}
  const select=doc.createElement('select'), form=doc.createElement('div'), preview=doc.createElement('pre')
  const show=doc.createElement('button'), insert=doc.createElement('button'), status=doc.createElement('p')
  select.setAttribute('aria-label','要求種別')
  for(const kind of Object.keys(fields)){
    const option=doc.createElement('option');option.value=kind;option.textContent=kind;select.append(option)
  }
  select.value=state.kind
  preview.style.whiteSpace='pre-wrap'
  show.type=insert.type='button';show.textContent='変換内容を確認'
  insert.textContent='選択原文の Draft に追記';insert.disabled=true
  status.setAttribute('role','status')
  let rendered=null
  function invalidate(){rendered=null;insert.disabled=true;preview.textContent='';status.textContent=''}
  function draw(){
    form.replaceChildren()
    for(const [key,label] of fields[state.kind]){
      const row=doc.createElement('label'), mode=doc.createElement('select'), input=doc.createElement('input')
      row.textContent=label+' '
      for(const k of valueKinds){
        const option=doc.createElement('option');option.value=k;option.textContent=labels[k];mode.append(option)
      }
      const entry=state.values[state.kind]??={}
      const value=entry[key]??={kind:'blank',value:''}
      mode.value=value.kind;input.value=value.value??'';input.disabled=value.kind!=='value'
      mode.setAttribute('aria-label',label+'の状態');input.setAttribute('aria-label',label+'の値')
      mode.onchange=()=>{value.kind=mode.value;input.disabled=value.kind!=='value';invalidate()}
      input.oninput=()=>{value.value=input.value;invalidate()}
      row.append(mode,input);form.append(row)
    }
  }
  select.onchange=()=>{state.kind=select.value;invalidate();draw()}
  show.onclick=()=>{
    try{rendered=structuredPreview(state.kind,state.values[state.kind]||{});preview.textContent=rendered;insert.disabled=false}
    catch(error){status.textContent=error.message}
  }
  insert.onclick=()=>{
    if(!rendered)return
    onInsert(rendered);insert.disabled=true;rendered=null
    status.textContent='編集欄の末尾に追記しました。原文との対応を確認してください。'
  }
  section.append(select,form,show,preview,insert,status);draw()
}
