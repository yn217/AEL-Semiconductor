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
    '<div class="decision-filters"><label>条件軸 <select data-axis></select></label>'+
    '<label>区分を検索 <input data-value list="decision-values"><datalist id="decision-values"></datalist></label>'+
    '<button data-add>絞り込む</button><button data-clear>条件を解除</button><span data-filters></span></div>'+
    '<p>Ctrl で複数選択、Shift で範囲選択できます。列境界はドラッグまたは矢印キーで調整します。</p>'+
    '<div class="decision-scroll"><table role="grid"><colgroup></colgroup><thead></thead><tbody></tbody></table></div>'+
    '<nav><button data-prev>前へ</button><button data-next>次へ</button></nav>'+
    '<section data-detail aria-label="セルの根拠"></section>'
  document.body.append(dialog)
  const status=dialog.querySelector('[role=status]'), head=dialog.querySelector('thead')
  const body=dialog.querySelector('tbody'), detail=dialog.querySelector('[data-detail]')
  const prev=dialog.querySelector('[data-prev]'), next=dialog.querySelector('[data-next]')
  let controller=null, offset=0n, following=null, digest=null
  const axisSelect=dialog.querySelector('[data-axis]'), valueInput=dialog.querySelector('[data-value]')
  const filters=new Map(), widths=new Map(), selected=new Map()
  let partitions={}, pivot=null
  const table=dialog.querySelector('table'), cols=table.querySelector('colgroup')
  function suggestions(){
    const term=valueInput.value.toLocaleLowerCase(),matches=[]
    for(const value of partitions[axisSelect.value]||[]){
      if(value.toLocaleLowerCase().includes(term))matches.push(value)
      if(matches.length===100)break
    }
    dialog.querySelector('#decision-values').replaceChildren(...matches.map(value=>{
      const option=document.createElement('option');option.value=value;return option
    }))
  }
  function options(){
    valueInput.value=''
    valueInput.setCustomValidity('')
    suggestions()
  }
  function filterLabels(){
    const box=dialog.querySelector('[data-filters]');box.replaceChildren()
    for(const [axis,value] of filters){
      const chip=document.createElement('button');chip.textContent=axis+' = '+value+' ×'
      chip.onclick=()=>{filters.delete(axis);filterLabels();page(0n)};box.append(chip)
    }
    dialog.querySelector('[data-clear]').disabled=!filters.size
  }
  axisSelect.onchange=options
  dialog.querySelector('[data-add]').onclick=()=>{
    const axis=axisSelect.value,value=valueInput.value
    if(!(partitions[axis]||[]).includes(value)){valueInput.setCustomValidity('区分を一覧から選択してください。');valueInput.reportValidity();return}
    valueInput.setCustomValidity('');filters.set(axis,value);filterLabels();page(0n)
  }
  valueInput.oninput=()=>{valueInput.setCustomValidity('');suggestions()}
  dialog.querySelector('[data-clear]').onclick=()=>{filters.clear();filterLabels();page(0n)}
  function columnWidths(){
    let total=0
    for(const [i,col] of [...cols.children].entries()){
      const width=widths.get(i)||150;col.style.width=width+'px';total+=width
    }
    table.style.width=total+'px'
  }
  function resizeHandle(th,i){
    const handle=document.createElement('span')
    handle.className='decision-resize';handle.tabIndex=0;handle.setAttribute('role','separator')
    handle.setAttribute('aria-label',th.textContent+' 列幅');handle.setAttribute('aria-orientation','vertical')
    function width(value){widths.set(i,Math.max(80,Math.min(600,value)));columnWidths()}
    handle.onpointerdown=event=>{
      const start=event.clientX,original=widths.get(i)||150
      handle.setPointerCapture(event.pointerId)
      handle.onpointermove=e=>width(original+e.clientX-start)
      handle.onlostpointercapture=()=>{handle.onpointermove=null}
    }
    handle.onkeydown=event=>{
      if(!['ArrowLeft','ArrowRight'].includes(event.key))return
      event.preventDefault();width((widths.get(i)||150)+(event.key==='ArrowRight'?16:-16))
    }
    th.append(handle)
  }
  function selectCell(td,row,col,event,show){
    const key=row+':'+col
    if(event.shiftKey&&pivot){
      selected.clear()
      for(let r=Math.min(row,pivot.row);r<=Math.max(row,pivot.row);r++)
        for(let c=Math.min(col,pivot.col);c<=Math.max(col,pivot.col);c++){
          const element=body.rows[r]?.cells[c]
          if(element)selected.set(r+':'+c,element)
        }
    }else{
      if(!event.ctrlKey&&!event.metaKey)selected.clear()
      if((event.ctrlKey||event.metaKey)&&selected.has(key))selected.delete(key)
      else selected.set(key,td)
      pivot={row,col}
    }
    for(const cell of body.querySelectorAll('td'))cell.setAttribute('aria-selected','false')
    for(const cell of selected.values())cell.setAttribute('aria-selected','true')
    if(selected.size===1&&selected.has(key))show()
    else{
      detail.replaceChildren()
      const summary=document.createElement('strong');summary.textContent=selected.size+' セル選択中';detail.append(summary)
    }
  }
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
    head.replaceChildren();body.replaceChildren();cols.replaceChildren();detail.replaceChildren()
    selected.clear();pivot=null
    prev.disabled=next.disabled=true
    try{
      const query=new URLSearchParams({snapshot:snapshot.snapshotId,start:String(start),size:String(size)})
      if(filters.size)query.set('filter',JSON.stringify(Object.fromEntries(filters)))
      const response=await request('/api/v1/decision-preview?'+query,{
        signal:active.signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      if(!response.ok)throw Error('候補を取得できません。表示版を確認してください。')
      const data=await response.json()
      if(active.signal.aborted)return
      if(data.snapshotId!==snapshot.snapshotId||digest&&digest!==data.previewDigest)
        throw Error('候補の版が変わりました。閉じて開き直してください。')
      digest=data.previewDigest
      partitions=data.partitions
      if(!axisSelect.options.length){
        axisSelect.replaceChildren(...data.axes.map(axis=>{const o=document.createElement('option');o.value=axis;o.textContent=axis;return o}))
        options()
      }
      filterLabels()
      offset=start;following=data.next
      status.textContent=data.title+' · '+(data.rows.length?start+1n:0n)+'–'+(start+BigInt(data.rows.length))+' / '+data.total
      const header=document.createElement('tr')
      for(const [i,label] of [...data.axes,...data.outputs].entries()){
        const col=document.createElement('col');cols.append(col)
        const th=document.createElement('th');th.textContent=label;th.scope='col';header.append(th);resizeHandle(th,i)
      }
      columnWidths()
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
          td.append(action);tr.append(td)
        }
        body.append(tr)
      }
      for(const [r,row] of [...body.rows].entries())for(const [c,td] of [...row.cells].entries()){
        td.tabIndex=0;td.setAttribute('aria-selected','false')
        const show=()=>c<data.axes.length?
          (detail.textContent=data.axes[c]+' = '+data.rows[r].selections[data.axes[c]]):
          inspect(data.rows[r].cells[c-data.axes.length],data.anchors,data.relatedLinks)
        td.onclick=event=>selectCell(td,r,c,event,show)
        td.onkeydown=event=>{
          if(event.key==='Enter'||event.key===' '){event.preventDefault();selectCell(td,r,c,event,show);return}
          const move={ArrowLeft:[0,-1],ArrowRight:[0,1],ArrowUp:[-1,0],ArrowDown:[1,0]}[event.key]
          const target=move&&body.rows[r+move[0]]?.cells[c+move[1]]
          if(target){event.preventDefault();target.focus();if(event.shiftKey)selectCell(target,r+move[0],c+move[1],event,()=>{})}
        }
      }
      prev.disabled=start===0n;next.disabled=following===null
    }catch(error){if(!active.signal.aborted)status.textContent=error.message}
  }
  button.onclick=()=>{digest=null;filters.clear();filterLabels();dialog.showModal();page(0n)}
  dialog.querySelector('[data-close]').onclick=()=>dialog.close()
  dialog.addEventListener('close',()=>controller?.abort())
  prev.onclick=()=>page(offset>size?offset-size:0n)
  next.onclick=()=>{if(following!==null)page(BigInt(following))}
}
