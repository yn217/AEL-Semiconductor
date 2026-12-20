// Context for the active requirement and its registered links. The inspector
// never changes review state or treats a proposed link as approved.
export function setupInspector(toggle,workspace,{file,openAnchor,openAll}){
  const panel=document.createElement('aside')
  panel.id='context-inspector';panel.hidden=true;panel.setAttribute('aria-label','選択対象の Inspector')
  toggle.setAttribute('aria-controls',panel.id);toggle.setAttribute('aria-expanded','false')
  workspace.after(panel)
  let context=null, selected=null, owner=null, page=0
  const node=(tag,text)=>{const el=document.createElement(tag);el.textContent=text;return el}
  const action=(text,fn)=>{const b=node('button',text);b.onclick=fn;return b}
  const states={approved:'承認済み',proposed:'候補',stale:'失効',rejected:'却下'}
  function render(){
    if(panel.hidden||!context)return
    const {requirement,impact}=context
    const header=node('header','Inspector'), close=action('閉じる',()=>setOpen(false))
    header.append(close)
    const title=node('h3',requirement.id+' · '+requirement.title)
    const text=requirement.statement||'要求本文は仕様ペインで確認してください。'
    const description=node('p',text.slice(0,2000))
    if(text.length>2000)description.append('…')
    const source=node('p','仕様 '+(requirement.sourceAnchors?.length??'未取得')+' 範囲')
    const total=impact.targetCount??impact.targets.length, size=20
    const list=node('div',''), start=page*size
    const targets=impact.targets.slice(start,start+size)
    for(const target of targets){
      const a=target.anchor, artifact=a&&file(a.artifact)
      const row=node('article','')
      if(!a?.valid||!artifact){row.append(node('small','未解決'));list.append(row);continue}
      const button=action(artifact.path+' · L'+a.snapshot.span.startLine,()=>openAnchor(a))
      if(selected===a.id)button.setAttribute('aria-current','true')
      row.append(button)
      for(const {ref,t,node:requirementNode} of target.refs.slice(0,3)){
        const detail=node('p',[states[t.reviewState]||t.reviewState,ref.role,requirementNode?.id].filter(Boolean).join(' · '))
        if(t.rationale)detail.append(node('small',t.rationale))
        row.append(detail)
      }
      if(target.refs.length>3)row.append(node('small','他 '+(target.refs.length-3)+' 件'))
      list.append(row)
    }
    const controls=node('nav','')
    if(impact.targets.length>size){
      const prev=action('前へ',()=>{page--;render()}),next=action('次へ',()=>{page++;render()})
      prev.disabled=page===0;next.disabled=start+size>=impact.targets.length
      controls.append(prev,node('small',start+1+'–'+Math.min(start+size,impact.targets.length)),next)
    }
    controls.append(action('関連箇所をすべて確認',openAll))
    panel.replaceChildren(header,title,description,source,node('h3','関連範囲 · '+total+' 件'),list,controls)
  }
  function setOpen(open){
    panel.hidden=!open;toggle.setAttribute('aria-expanded',String(open))
    if(open)render();else toggle.focus()
  }
  toggle.onclick=()=>setOpen(panel.hidden)
  return {update(requirement,impact,jump){
    const next=jump?.artifact?jump.id:null
    if(owner!==requirement.id){owner=requirement.id;page=0;selected=null}
    if(next)selected=next
    const changed=context?.requirement!==requirement||context?.impact!==impact||context?.selected!==selected
    context={requirement,impact,selected}
    if(changed)render()
  }}
}
