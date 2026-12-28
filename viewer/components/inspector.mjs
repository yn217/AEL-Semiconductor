import {statusAxisList,requirementStatusAxes} from './status-badge.mjs'

// Context for the active requirement and its registered links. The inspector
// never changes review state or treats a proposed link as approved.
export function comparisonSegments(statement,source){
  const a=Array.from(statement.replace(/\s+/gu,' ').trim())
  const b=Array.from(source.replace(/\s+/gu,' ').trim())
  const left=a.join(''),right=b.join(''), match=right.indexOf(left)
  const part=(values,kind)=>values.length?{text:values.join(''),kind}:null
  if(left&&match>=0){
    const start=Array.from(right.slice(0,match)).length
    return {statement:[part(a,'equal')].filter(Boolean),source:[
      part(b.slice(0,start),'context'),part(b.slice(start,start+a.length),'equal'),
      part(b.slice(start+a.length),'context')].filter(Boolean)}
  }
  let prefix=0,suffix=0
  while(prefix<a.length&&prefix<b.length&&a[prefix]===b[prefix])prefix++
  while(suffix<a.length-prefix&&suffix<b.length-prefix&&a[a.length-1-suffix]===b[b.length-1-suffix])suffix++
  const segments=values=>[part(values.slice(0,prefix),'equal'),
    part(values.slice(prefix,values.length-suffix),'changed'),
    part(values.slice(values.length-suffix),'equal')].filter(Boolean)
  return {statement:segments(a),source:segments(b)}
}

export function setupInspector(toggle,workspace,{file,openAnchor,openAll,checkSource,openSource}){
  const panel=document.createElement('aside')
  panel.id='context-inspector';panel.hidden=true;panel.setAttribute('aria-label','選択対象の Inspector')
  toggle.setAttribute('aria-controls',panel.id);toggle.setAttribute('aria-expanded','false')
  workspace.after(panel)
  let context=null, selected=null, owner=null, page=0, sourceCheck=null, sourceRequest=null, sourceError=''
  const node=(tag,text)=>{const el=document.createElement(tag);el.textContent=text;return el}
  const action=(text,fn)=>{const b=node('button',text);b.onclick=fn;return b}
  const states={approved:'承認済み',proposed:'候補',stale:'失効',rejected:'却下'}
  const diffDialog=document.createElement('dialog')
  diffDialog.className='requirement-source-diff'
  diffDialog.setAttribute('aria-label','要求文と原文の左右比較')
  document.body.append(diffDialog)
  function showSourceDiff(result){
    const header=node('header','要求文と原文の左右比較')
    header.append(action('閉じる',()=>diffDialog.close()))
    const select=document.createElement('select')
    select.setAttribute('aria-label','比較する原文アンカー')
    result.sources.forEach((item,i)=>select.add(new Option(item.anchorId+' · '+(item.artifactId||''),String(i))))
    const columns=node('div',''), status=node('p','空白を正規化した表示です。強調は共通の先頭・末尾を除いた範囲です。')
    columns.className='requirement-source-columns'
    const jump=action('選択した原文へ移動',()=>{
      const item=result.sources[Number(select.value)]
      if(!item?.span||item.status!=='available')return
      diffDialog.close();openSource(item,result.requirementId)
    })
    function renderPair(){
      const item=result.sources[Number(select.value)]
      jump.disabled=item?.status!=='available'
      columns.replaceChildren()
      const pair=item?.status==='available'?comparisonSegments(result.statement,item.text):
        {statement:[{text:result.statement,kind:'context'}],source:[]}
      for(const [label,segments] of [['構造化要求',pair.statement],['仕様原文',pair.source]]){
        const column=node('section',''), heading=node('strong',label), body=node('pre','')
        for(const segment of segments){
          const part=node(segment.kind==='changed'?'mark':'span',segment.text)
          part.className='source-diff-'+segment.kind;body.append(part)
        }
        if(!segments.length)body.textContent='取得できる本文がありません。'
        column.append(heading,body);columns.append(column)
      }
    }
    select.onchange=renderPair
    diffDialog.replaceChildren(header,select,status,columns,jump)
    renderPair();diffDialog.showModal()
  }
  function render(){
    if(panel.hidden||!context)return
    const {requirement,impact,patterns}=context
    const header=node('header','Inspector'), close=action('閉じる',()=>setOpen(false))
    header.append(close)
    const title=node('h3',requirement.id+' · '+requirement.title)
    const text=requirement.statement||'要求本文は仕様ペインで確認してください。'
    const description=node('p',text.slice(0,2000))
    if(text.length>2000)description.append('…')
    const source=node('p','仕様 '+(requirement.deferredSourceCount??requirement.sourceAnchors?.length??'未取得')+' 範囲')
    const comparison=node('section','')
    comparison.className='inspector-source-check'
    const check=action(sourceRequest?'照合中…':'原文と要求文を照合',async()=>{
      if(sourceRequest)return
      const request=sourceRequest=new AbortController()
      sourceError='';render()
      try{
        const result=await checkSource(requirement.id,request.signal)
        if(!request.signal.aborted)sourceCheck=result
      }catch(error){if(!request.signal.aborted)sourceError=error.message}
      finally{if(sourceRequest===request){sourceRequest=null;render()}}
    })
    check.disabled=!!sourceRequest
    comparison.append(check)
    if(sourceError)comparison.append(node('p',sourceError))
    if(sourceCheck){
      const labels={contained:'要求文が原文に含まれます',different:'文字列が一致しません。意味の確認が必要です。',
        unknown:'原文を取得できない範囲があります。',empty:'比較する本文がありません。'}
      comparison.append(node('p',labels[sourceCheck.status]||'未判定'))
      comparison.append(node('strong','構造化要求'),node('p',sourceCheck.statement))
      for(const item of sourceCheck.sources){
        comparison.append(node('small',item.anchorId+' · '+(item.artifactId||'')),
          node('p',item.text??'取得不可'))
      }
      comparison.append(node('small','空白を正規化した文字列照合です。意味の一致は判定しません。'))
      comparison.append(action('左右で比較',()=>showSourceDiff(sourceCheck)))
    }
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
    const axes=node('section','')
    axes.setAttribute('aria-label','独立した状態')
    axes.append(node('h3','状態の内訳'),statusAxisList(document,requirementStatusAxes(requirement,impact,patterns)),
      node('small','関連付けの承認は意味一致・検証結果・人間承認を示しません。'))
    panel.replaceChildren(header,title,description,source,axes,comparison,node('h3','関連範囲 · '+total+' 件'),list,controls)
  }
  function setOpen(open){
    panel.hidden=!open;toggle.setAttribute('aria-expanded',String(open))
    if(open)render();else toggle.focus()
  }
  toggle.onclick=()=>setOpen(panel.hidden)
  return {update(requirement,impact,jump,scope,patterns=[]){
    const next=jump?.artifact?jump.id:null
    const identity=JSON.stringify([scope,requirement.id])
    const scopeChanged=owner!==identity
    if(scopeChanged){
      sourceRequest?.abort();sourceRequest=null;sourceCheck=null;sourceError=''
      if(diffDialog.open)diffDialog.close()
      diffDialog.replaceChildren()
      owner=identity;page=0;selected=null
    }
    if(next)selected=next
    const changed=scopeChanged||context?.requirement!==requirement||context?.impact!==impact||context?.selected!==selected||
      !!context?.patterns?.length!==!!patterns.length
    context={requirement,impact,selected,patterns}
    if(changed)render()
  }}
}
