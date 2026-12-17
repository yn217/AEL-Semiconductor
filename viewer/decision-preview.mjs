const stateLabels={defined:'記述あり',undefined:'未定義',unknown:'未判定',conflict:'競合',needs_review:'要レビュー'}
function valueLabel(value){
  if(value.kind==='literal')return value.value.type+': '+value.value.value
  if(value.kind==='expression')return value.text
  return value.kind+(value.reason?' · '+value.reason:'')
}

export function setupDecisionPreview(button,{request,snapshot}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview'
  dialog.setAttribute('aria-label','決定表の候補評価')
  dialog.innerHTML='<header><strong>決定表の候補評価</strong><button data-close>閉じる</button></header>'+
    '<p>未承認の仕様候補。実行結果や検証合格を表しません。</p><p role="status"></p>'+
    '<div class="decision-scroll"><table><thead></thead><tbody></tbody></table></div>'+
    '<nav><button data-prev>前へ</button><button data-next>次へ</button></nav>'+
    '<section data-detail aria-label="セルの根拠"></section>'
  document.body.append(dialog)
  const status=dialog.querySelector('[role=status]'), head=dialog.querySelector('thead')
  const body=dialog.querySelector('tbody'), detail=dialog.querySelector('[data-detail]')
  const prev=dialog.querySelector('[data-prev]'), next=dialog.querySelector('[data-next]')
  let controller=null, offset=0n, following=null, digest=null
  const size=20n
  function inspect(cell,anchors,relatedLinks){
    detail.replaceChildren()
    const title=document.createElement('strong')
    title.textContent=cell.outputId+' · '+(stateLabels[cell.specificationState]||cell.specificationState)
    detail.append(title)
    for(const value of cell.expectationCandidates){
      const p=document.createElement('p')
      p.textContent=valueLabel(value)
      detail.append(p)
      for(const id of value.sourceAnchorRefs){
        const link=document.createElement('button'), anchor=anchors[id]
        link.textContent=id+(anchor?' · 原文へ':' · 根拠未解決')
        link.disabled=!anchor
        link.onclick=()=>{
          dialog.close()
          window.dispatchEvent(new CustomEvent('sael:source-jump',{detail:{
            artifact:anchor.artifact,span:anchor.span,search:true}}))
        }
        detail.append(link)
        const related=relatedLinks[id]
        if(related?.total){
          const heading=document.createElement('p')
          heading.textContent='同じ原文根拠を持つ要求の関連候補 · '+related.total+' 件'
          detail.append(heading)
          for(const item of related.items){
            const source=document.createElement('button')
            const review={approved:'承認済み',proposed:'候補'}[item.reviewState]||item.reviewState
            source.textContent=item.requirementId+' · '+item.artifactKind+' · '+item.anchorId+' · '+review
            source.onclick=()=>{
              dialog.close()
              window.dispatchEvent(new CustomEvent('sael:source-jump',{detail:{
                artifact:item.artifact,span:item.span,relatedIds:[item.requirementId],search:true}}))
            }
            detail.append(source)
          }
          if(related.total>related.items.length){
            const more=document.createElement('small')
            more.textContent='先頭 '+related.items.length+' 件を表示しています。'
            detail.append(more)
          }
        }
      }
    }
  }
  async function page(start){
    controller?.abort()
    const active=controller=new AbortController()
    status.textContent='候補を読み込み中…'
    head.replaceChildren();body.replaceChildren();detail.replaceChildren()
    prev.disabled=next.disabled=true
    try{
      const query=new URLSearchParams({snapshot:snapshot.snapshotId,start:String(start),size:String(size)})
      const response=await request('/api/v1/decision-preview?'+query,{
        signal:active.signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      if(!response.ok)throw Error('候補を取得できません。表示版を確認してください。')
      const data=await response.json()
      if(active.signal.aborted)return
      if(data.snapshotId!==snapshot.snapshotId||digest&&digest!==data.previewDigest)
        throw Error('候補の版が変わりました。閉じて開き直してください。')
      digest=data.previewDigest
      offset=start;following=data.next
      status.textContent=data.title+' · '+(data.rows.length?start+1n:0n)+'–'+(start+BigInt(data.rows.length))+' / '+data.total
      const header=document.createElement('tr')
      for(const label of [...data.axes,...data.outputs]){
        const th=document.createElement('th');th.textContent=label;th.scope='col';header.append(th)
      }
      head.append(header)
      for(const row of data.rows){
        const tr=document.createElement('tr')
        for(const axis of data.axes){
          const td=document.createElement('td');td.textContent=row.selections[axis];tr.append(td)
        }
        for(const cell of row.cells){
          const td=document.createElement('td'), action=document.createElement('button')
          action.textContent=(stateLabels[cell.specificationState]||cell.specificationState)+' · '+
            (cell.expectationCandidates.map(valueLabel).join(' / ')||'根拠なし')
          action.onclick=()=>inspect(cell,data.anchors,data.relatedLinks)
          td.append(action);tr.append(td)
        }
        body.append(tr)
      }
      prev.disabled=start===0n;next.disabled=following===null
    }catch(error){if(!active.signal.aborted)status.textContent=error.message}
  }
  button.onclick=()=>{digest=null;dialog.showModal();page(0n)}
  dialog.querySelector('[data-close]').onclick=()=>dialog.close()
  dialog.addEventListener('close',()=>controller?.abort())
  prev.onclick=()=>page(offset>size?offset-size:0n)
  next.onclick=()=>{if(following!==null)page(BigInt(following))}
}
