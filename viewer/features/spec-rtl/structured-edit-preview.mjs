import {mountNumericConstraintPreview} from './numeric-constraint-preview.mjs'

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
    if(entry.kind==='value'&&/[\r\n]/.test(entry.value))throw Error('値は1行で入力してください')
    lines.push('- '+label+' · '+labels[entry.kind]+(entry.kind==='value'?' · '+entry.value:''))
  }
  return lines.join('\n')
}

export function structuredChanges(beforeKind,before,afterKind,after){
  const changes=[]
  if(beforeKind!==afterKind)changes.push({field:'kind',before:beforeKind,after:afterKind})
  const normalize=v=>v?.kind==='value'?{kind:'value',value:v.value??''}:{kind:v?.kind??'blank'}
  const keys=new Set([...(fields[beforeKind]||[]),...(fields[afterKind]||[])].map(([key])=>key))
  for(const field of keys){
    const a=normalize(before?.[field]),b=normalize(after?.[field])
    if(JSON.stringify(a)!==JSON.stringify(b))changes.push({field,before:a,after:b})
  }
  return changes
}

// Recognize only blocks emitted by structuredPreview. Other Markdown remains untouched.
export function findStructuredBlock(text){
  if(typeof text!=='string')return null
  const headings=/^### (REQ|ACCEPT)\r?$/gm
  let match, found=null
  while((match=headings.exec(text))){
    const kind=match[1], start=match.index
    const rest=text.slice(start).split('\n'), values={}
    if(rest.length<fields[kind].length+1)continue
    let valid=true
    for(const [i,[key,label]] of fields[kind].entries()){
      const line=rest[i+1].replace(/\r$/,''), prefix='- '+label+' · '
      if(!line.startsWith(prefix)){valid=false;break}
      const value=line.slice(prefix.length)
      const mode=valueKinds.find(k=>k==='value'?value.startsWith(labels[k]+' · '):value===labels[k])
      if(!mode){valid=false;break}
      values[key]=mode==='value'?{kind:mode,value:value.slice(labels.value.length+3)}:{kind:mode}
    }
    if(!valid)continue
    const block=rest.slice(0,fields[kind].length+1).join('\n').replace(/\r$/,'')
    if(structuredPreview(kind,values)!==block.replace(/\r\n/g,'\n'))continue
    found={start,end:start+block.length,kind,values}
  }
  return found
}

export function mountStructuredPreview(doc,parent,state,onInsert){
  const section=doc.createElement('details'), summary=doc.createElement('summary')
  summary.textContent='構造化メモから Markdown を作成'
  section.append(summary);parent.append(section)
  state.kind??='REQ';state.values??={}
  const initialKind=state.kind, initialValues=structuredClone(state.values[state.kind]||{})
  const select=doc.createElement('select'), form=doc.createElement('div'), preview=doc.createElement('pre')
  form.style.cssText='display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:6px;margin:8px 0'
  const show=doc.createElement('button'), insert=doc.createElement('button'), status=doc.createElement('p')
  select.setAttribute('aria-label','要求種別')
  for(const kind of Object.keys(fields)){
    const option=doc.createElement('option');option.value=kind;option.textContent=kind;select.append(option)
  }
  select.value=state.kind
  preview.style.whiteSpace='pre-wrap'
  show.type=insert.type='button';show.textContent='変換内容を確認'
  insert.textContent='編集欄に反映';insert.disabled=true
  status.setAttribute('role','status')
  let rendered=null
  function invalidate(){rendered=null;insert.disabled=true;preview.textContent='';status.textContent=''}
  function draw(){
    form.replaceChildren()
    for(const [key,label] of fields[state.kind]){
      const row=doc.createElement('label'), mode=doc.createElement('select'), input=doc.createElement('input')
      row.style.cssText='display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:4px;align-items:center'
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
    try{
      const values=state.values[state.kind]||{}
      rendered=structuredPreview(state.kind,values)
      const changes=structuredChanges(initialKind,initialValues,state.kind,values)
      preview.textContent=rendered+'\n\n変更項目\n'+(changes.map(c=>c.field+' · '+JSON.stringify(c.before)+' → '+JSON.stringify(c.after)).join('\n')||'変更なし')
      insert.disabled=false
    }
    catch(error){status.textContent=error.message}
  }
  insert.onclick=()=>{
    if(!rendered)return
    try{
      onInsert(rendered);insert.disabled=true;rendered=null
      status.textContent='編集欄に反映しました。原文との対応を確認してください。'
    }catch(error){status.textContent=error.message}
  }
  section.append(select,form)
  mountNumericConstraintPreview(doc,section,value=>{
    const entry=state.values[state.kind]??={}
    entry.width={kind:'value',value}
    invalidate();draw()
    status.textContent='幅欄に反映しました。Markdown の変換内容を確認してください。'
  })
  section.append(show,preview,insert,status);draw()
}
