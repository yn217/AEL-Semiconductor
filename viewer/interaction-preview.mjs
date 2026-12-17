export function setupInteractionPreview(button,{request,snapshot}){
  const dialog=document.createElement('dialog')
  dialog.className='interaction-preview'
  dialog.setAttribute('aria-label','動作組合せ候補')
  dialog.innerHTML=`<header><strong>動作組合せ候補</strong><button data-close>閉じる</button></header>
    <p>手動候補の期待です。実測結果や承認を表しません。</p>
    <label>時間関係 <select data-kind></select></label><p role="status"></p>
    <nav><button data-up>行の前へ</button><button data-down>行の次へ</button>
      <button data-left>列の前へ</button><button data-right>列の次へ</button></nav>
    <div data-matrix class="decision-scroll"></div><section data-cases></section>
    <section data-timeline></section><section data-detail></section>`
  document.body.append(dialog)
  const el=key=>dialog.querySelector('[data-'+key+']')
  const status=dialog.querySelector('[role=status]'), size=12
  const labels={same_edge:'同 edge',before:'前後',during:'実行中',overlap:'重複',interrupted_by:'中断'}
  let controller=null, row=0, col=0, kind='same_edge', digest=null
  function node(tag,text){const n=document.createElement(tag);n.textContent=text;return n}
  function action(text,fn){const b=node('button',text);b.onclick=fn;return b}
  function begin(){controller?.abort();controller=new AbortController();return controller.signal}
  async function get(params,signal){
    const query=new URLSearchParams({snapshot:snapshot.snapshotId,...params})
    const res=await request('/api/v1/interaction-preview?'+query,{signal,headers:{'X-SAEL-Session':snapshot.session||''}})
    if(!res.ok)throw Error('動作組合せを取得できません。')
    const data=await res.json()
    if(signal.aborted)throw Error('cancelled')
    if(data.snapshotId!==snapshot.snapshotId||digest&&data.previewDigest!==digest)
      throw Error('候補の版が変わりました。閉じて開き直してください。')
    digest=data.previewDigest
    return data
  }
  function fail(error,signal){if(!signal.aborted)status.textContent=error.message}
  async function matrix(){
    const signal=begin()
    el('cases').replaceChildren();el('timeline').replaceChildren();el('detail').replaceChildren()
    el('matrix').replaceChildren();status.textContent='読み込み中…'
    try{
      const data=await get({row:String(row),col:String(col),size:String(size),relation:kind},signal)
      if(data.relationKinds.length&&!data.relationKinds.includes(kind)){
        kind=data.relationKinds[0];return matrix()
      }
      const select=el('kind')
      select.replaceChildren(...data.relationKinds.map(k=>{const o=node('option',labels[k]||k);o.value=k;return o}))
      select.value=kind
      status.textContent=data.title+' · 操作 '+data.total+' 件 · '+(row+1)+'行 / '+(col+1)+'列'
      el('up').disabled=row===0;el('left').disabled=col===0
      el('down').disabled=row+size>=data.total;el('right').disabled=col+size>=data.total
      const counts=new Map(data.cells.map(c=>[c.left+'|'+c.right,c.count]))
      const table=node('table',''), head=node('tr','');head.append(node('th','A / B'))
      for(const right of data.columns)head.append(node('th',right))
      table.append(head)
      for(const left of data.rows){
        const tr=node('tr','');tr.append(node('th',left))
        for(const right of data.columns){
          const td=node('td',''), count=counts.get(left+'|'+right)||0
          td.append(action(count?String(count):'—',()=>cases(left,right,0)))
          td.firstChild.dataset.left=left;td.firstChild.dataset.right=right
          td.firstChild.setAttribute('aria-label',left+' / '+right+' · '+count+' 件')
          td.firstChild.disabled=!count;tr.append(td)
        }
        table.append(tr)
      }
      el('matrix').append(table)
    }catch(error){fail(error,signal)}
  }
  async function cases(left,right,start){
    const signal=begin()
    el('cases').replaceChildren();el('timeline').replaceChildren();el('detail').replaceChildren()
    try{
      const data=await get({left,right,relation:kind,start:String(start),size:'20'},signal)
      const list=el('cases');list.append(node('h3',left+' / '+right+' · '+data.total+' 件'))
      for(const c of data.cases)list.append(action(c.id+' · '+c.title,()=>detail(c.id)))
      if(start)list.append(action('前の候補',()=>cases(left,right,Math.max(0,start-20))))
      if(data.next!==null)list.append(action('次の候補',()=>cases(left,right,data.next)))
    }catch(error){fail(error,signal)}
  }
  function jump(artifact,span,relatedIds=[]){
    dialog.close()
    window.dispatchEvent(new CustomEvent('sael:source-jump',{detail:{artifact,span,relatedIds,search:true}}))
  }
  async function editDraft(caseId,expectationId,anchorId,previewDigest){
    const signal=begin(), panel=el('detail')
    panel.replaceChildren(node('p','修正案の根拠を取得中…'))
    try{
      const query=new URLSearchParams({snapshot:snapshot.snapshotId,case:caseId,expectation:expectationId})
      const response=await request('/api/v1/gap-drafts?'+query,{signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      if(!response.ok)throw Error('修正案の根拠を取得できません。')
      const ctx=await response.json()
      if(signal.aborted)return
      if(ctx.snapshotId!==snapshot.snapshotId||ctx.previewDigest!==previewDigest||!ctx.anchors[anchorId])
        throw Error('根拠の版が変わりました。候補を開き直してください。')
      const anchor=ctx.anchors[anchorId], form=node('form',''), original=node('pre',anchor.text)
      const selection=document.createElement('select'), replacement=document.createElement('textarea')
      const reason=document.createElement('textarea'), status=node('p','原文は変更されません。')
      const fresh=document.createElement('option');fresh.value='';fresh.textContent='新しい修正案';selection.append(fresh)
      const drafts=ctx.drafts.filter(d=>d.anchorId===anchorId)
      for(const d of drafts){
        const option=document.createElement('option');option.value=d.draftId
        const stale=d.snapshotId!==ctx.snapshotId||d.previewDigest!==ctx.previewDigest
        option.textContent=d.draftId+' · r'+d.revision+(stale?' · 旧版':'');option.disabled=stale;selection.append(option)
      }
      const label=(text,control)=>{const l=node('label',text);l.append(control);return l}
      const submit=node('button','修正案を保存');submit.type='submit'
      replacement.value=anchor.text;replacement.maxLength=16384;reason.maxLength=2000;reason.required=true
      selection.onchange=()=>{
        const d=drafts.find(item=>item.draftId===selection.value)
        replacement.value=d?.replacement??anchor.text;reason.value=d?.reason??''
      }
      let pending=null, busy=false
      form.onsubmit=async event=>{
        event.preventDefault()
        if(busy||!reason.value.trim()||replacement.value===anchor.text)return
        const d=drafts.find(item=>item.draftId===selection.value)
        const fields={expectedSnapshotId:ctx.snapshotId,profileId:ctx.profileId,previewDigest:ctx.previewDigest,
          caseId,expectationId,anchorId,draftId:d?.draftId||null,expectedRevision:d?.revision||0,
          replacement:replacement.value,reason:reason.value}
        const signature=JSON.stringify(fields)
        if(!pending||pending.signature!==signature)pending={signature,id:crypto.randomUUID().replaceAll('-','')}
        busy=true;submit.disabled=true
        try{
          const res=await request('/api/v1/gap-drafts',{method:'POST',headers:{'Content-Type':'application/json',
            'X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},body:JSON.stringify({...fields,requestId:pending.id})})
          if(res.status===409){status.textContent='版競合です。入力を保持しています。候補を開き直してください。';return}
          if(!res.ok)throw Error('修正案を保存できませんでした。')
          const saved=await res.json();pending=null
          status.textContent=saved.draftId+' · r'+saved.revision+' を保存しました。原文は未変更です。'
          drafts.splice(0,drafts.length,...drafts.filter(x=>x.draftId!==saved.draftId),saved)
          let option=Array.from(selection.options).find(o=>o.value===saved.draftId)
          if(!option){option=document.createElement('option');option.value=saved.draftId;selection.append(option)}
          option.textContent=saved.draftId+' · r'+saved.revision;selection.value=saved.draftId
        }catch(error){status.textContent=error.message+' 同じ内容で再送できます。'}
        finally{busy=false;submit.disabled=false}
      }
      form.append(label('修正案',selection),node('p','原文 · '+anchorId),original,
        label('修正後の原文案',replacement),label('理由',reason),submit,status)
      if(ctx.draftCount>ctx.drafts.length)form.append(node('p','先頭 '+ctx.drafts.length+' / '+ctx.draftCount+' 件を表示しています。'))
      panel.replaceChildren(node('strong','仕様修正案の下書き'),form)
    }catch(error){if(!signal.aborted)panel.replaceChildren(node('p',error.message))}
  }
  async function detail(id,start=0){
    const signal=begin();el('timeline').replaceChildren();el('detail').replaceChildren()
    try{
      const data=await get({case:id,start:String(start),size:'50'},signal), c=data.case, out=el('timeline')
      out.append(node('h3',c.id+' · '+c.title),node('p','初期条件 · '+c.initial))
      const table=node('table',''), header=node('tr','')
      for(const label of ['edge / domain','pre','sample','post'])header.append(node('th',label))
      table.append(header)
      const refs=new Map(c.expectations.map(e=>[e.id,e]))
      function inspect(e){
        const panel=el('detail');panel.replaceChildren(node('strong',e.observable+' · '+e.phase+' · '+e.value))
        for(const ref of e.sourceAnchorRefs){
          const a=data.anchors[ref]
          if(a)panel.append(action(ref+' · 原文へ',()=>jump(a.artifact,a.span)))
          else panel.append(node('p',ref+' · 根拠未解決'))
          if(a)panel.append(action(ref+' · 修正案を編集',()=>editDraft(id,e.id,ref,data.previewDigest)))
          for(const link of data.relatedLinks[ref]?.items||[]){
            panel.append(action(link.requirementId+' · '+link.artifactKind+' · '+link.reviewState,
              ()=>jump(link.artifact,link.span,[link.requirementId])))
          }
        }
      }
      for(const step of [...c.steps].sort((a,b)=>a.edge-b.edge)){
        const tr=node('tr',''), phases={pre:node('td',''),sample:node('td',''),post:node('td','')}
        tr.append(node('th','E'+step.edge+' · '+step.domainRef))
        for(const [signal,value] of Object.entries(step.stimuli||{}))phases.pre.append(node('div',signal+'='+value))
        for(const o of c.occurrences.filter(o=>o.stepRef===step.id))
          phases.sample.append(node('div',o.operationId+' · '+o.phaseId))
        for(const e of refs.values())if(e.stepRef===step.id)
          phases[e.phase].append(action(e.observable+'='+e.value,()=>inspect(e)))
        tr.append(phases.pre,phases.sample,phases.post);table.append(tr)
      }
      out.append(table)
      if(start)out.append(action('前の edge',()=>detail(id,Math.max(0,start-50))))
      if(data.nextStep!==null)out.append(action('次の edge',()=>detail(id,data.nextStep)))
    }catch(error){fail(error,signal)}
  }
  el('kind').onchange=()=>{kind=el('kind').value;row=col=0;matrix()}
  el('up').onclick=()=>{row=Math.max(0,row-size);matrix()}
  el('down').onclick=()=>{row+=size;matrix()}
  el('left').onclick=()=>{col=Math.max(0,col-size);matrix()}
  el('right').onclick=()=>{col+=size;matrix()}
  el('close').onclick=()=>dialog.close()
  dialog.addEventListener('close',()=>controller?.abort())
  button.onclick=()=>{row=col=0;kind='same_edge';digest=null;dialog.showModal();matrix()}
}
