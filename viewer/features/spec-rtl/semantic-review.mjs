import {matchesJudgmentReceipt} from '../../services/judgment-recovery.mjs'
import {searchArtifactPage} from '../../services/artifact-catalog.mjs'
import {mountComparisonLayout} from '../workflow/comparison-layout.mjs'
import {reverseCoverageLabel,reverseLinkLabel,validSignalName} from './rtl-signal-compare.mjs'
import {compareExplicitAspect,explicitRequirementValues} from './explicit-comparison.mjs'

// Only show explicitly recorded fields. An absent field remains unknown.
export function aspectRequirementEvidence(requirement,aspect){
  if(!requirement)return []
  if(aspect==='scope')return requirement.applicability?[{label:'適用条件',value:requirement.applicability}]:[]
  const fields={guard:'condition',effect:'expected',exception:'exceptions',timing:'timing',width:'width',priority:'priority',clock_reset:'clockReset'}
  const field=fields[aspect]
  if(!field)return []
  return (requirement.acceptance||[]).filter(a=>!requirement.selectedFieldId||a.id===requirement.selectedFieldId)
    .filter(a=>a[field]!==undefined&&a[field]!==null&&a[field]!=='')
    .map(a=>({label:a.id,value:a[field]}))
}

// Each axis is sourced independently. A linked trace or a human MATCH never
// supplies a formal or execution result for the comparison.
export function reviewStatusAxes(context,judgment){
  const current=context?.linkState==='LINKED'&&judgment?.freshness==='CURRENT'
  const execution=context?.linkState==='LINKED'&&context?.requirementExecution?.scope==='requirement'&&
    context.requirementExecution.requirementId===context.requirement?.id ? context.requirementExecution : null
  return [
    {axis:'link',value:context?.linkState||'UNLINKED'},
    {axis:'semantic',value:current?(judgment.state||'UNKNOWN'):'UNKNOWN'},
    {axis:'formal',value:'未関連付け'},
    {axis:'execution',value:execution ? `要求 ${execution.requirementId} · ${execution.state}` : '未関連付け'},
    {axis:'human',value:current&&judgment.version>0?'記録済み':'未記録'}
  ]
}

export function setupSemanticReview(button,{request,snapshot,getRequirement,catalog}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview rtl-semantic-review'
  dialog.setAttribute('aria-label','RTL 意味レビュー')
  dialog.style.cssText='width:min(1050px,94vw);max-height:90vh;overflow:auto'
  dialog.innerHTML=`<header><strong>RTL 意味レビュー</strong><button data-close>閉じる</button></header>
    <p>関連付け承認と意味判断は独立しています。instance はComponentの経路検査と照合します。</p>
    <form data-search><label>Trace・要求検索 <input data-query maxlength="128"></label>
      <label>関連付け状態 <select data-filter><option value="all">すべて</option><option value="approved">承認済み</option>
        <option value="proposed">候補</option><option value="reproposed">再提案</option><option value="deferred">保留</option>
        <option value="stale">失効</option><option value="rejected">却下</option><option value="invalid">無効</option></select></label>
      <button>検索</button></form>
    <div data-results></div><nav><button data-prev>前へ</button> <small data-count></small> <button data-next>次へ</button></nav>
    <form data-open><label>Trace ID <input data-trace required></label>
      <label>instance path <input data-instance required placeholder="top.u_fifo"></label><button>比較を開く</button></form>
    <details><summary>RTL から逆引き</summary>
      <p>選択moduleの構文上の代入を登録Traceと照合します。未対応表示は仕様不存在の証明ではありません。</p>
      <form data-reverse><label>RTL ファイル検索 <input data-file-query type="search"></label>
        <label>RTL <select data-artifact required></select></label><button type="button" data-file-more>検索の続きを表示</button>
        <label>module <input data-module required></label>
        <label>信号名 <input data-symbol maxlength="256" placeholder="空欄で全代入"></label><button>代入一覧</button></form>
      <p data-reverse-status role="status"></p><div data-reverse-list></div>
      <button data-reverse-prev>前へ</button> <button data-reverse-next>次へ</button>
    </details>
    <nav data-trace-nav aria-label="検索結果の連続確認">
      <button type="button" data-trace-prev disabled>前の関連付け</button>
      <span data-position></span>
      <button type="button" data-trace-next disabled>次の関連付け</button>
    </nav>
    <p data-status role="status"></p>
    <div data-compare hidden style="display:none">
      <div data-panes>
        <section><h3>要求</h3><div data-spec></div></section>
        <section><h3>RTL 根拠</h3><div data-rtl></div></section>
      </div>
      <section data-status-axes aria-label="独立した判断状態"></section>
      <nav data-evidence-nav aria-label="比較根拠への移動">
        <button type="button" data-go-spec>仕様根拠へ</button>
        <button type="button" data-go-rtl>RTL 根拠へ</button>
      </nav>
      <section data-aspect-evidence aria-label="判断項目の仕様根拠"></section>
      <form data-judge style="position:sticky;bottom:0;background:var(--panel,Canvas);border-top:1px solid;padding:.5rem"><label>判断項目 <select data-aspect></select></label>
        <button type="button" data-next-unresolved>次の未一致・未判断項目</button>
        <small data-aspect-progress role="status"></small>
        <label>意味判断 <select data-state><option>UNKNOWN</option><option>PARTIAL</option>
          <option>MISMATCH</option><option value="MATCH">MATCH</option></select></label>
        <label>根拠・理由 <textarea data-reason required maxlength="2000"></textarea></label>
        <label><input type="checkbox" data-confirm> 対象版と根拠を確認した</label>
        <button data-save disabled>人間判断を記録</button>
        <button data-save-next disabled>記録して次の関連付けへ</button>
        <div data-conflict hidden role="alert">
          <p data-conflict-text></p>
          <button type="button" data-use-current>下書きを破棄して記録済みの判断を表示</button>
          <button type="button" data-reapply>最新版を確認して下書きを再適用</button>
        </div>
      </form>
    </div>`
  document.body.append(dialog)
  const $=name=>dialog.querySelector('[data-'+name+']')
  mountComparisonLayout(document,$('panes'),[$('spec').parentElement,$('rtl').parentElement],{layoutKey:'rtl-semantic-review'})
  let current=null, offset=0, total=0, ticket=0, searchTicket=0, key=null, busy=false
  const drafts=new Map(), comparisonPositions=new Map(), explicitDrafts=new Map()
  let matches=[],searching=false,searchController=null,searchScope=null,readController=null
  let preferredAspect=null
  let fileCursor=0,reverseOffset=0,reverseNext=null,reverseTicket=0,reverseBasis=null,reverseController=null
  function filesPage(reset=true){
    const page=searchArtifactPage(catalog,{kind:'rtl',query:$('file-query').value,start:reset?0:fileCursor,size:30})
    const select=$('artifact'),previous=select.value
    if(reset)select.replaceChildren()
    for(const f of page.items)select.add(new Option(f.path+' · '+f.id,f.id))
    if([...select.options].some(o=>o.value===previous))select.value=previous
    fileCursor=page.next;$('file-more').disabled=fileCursor===null
  }
  let fileTimer=0
  $('file-query').oninput=()=>{clearTimeout(fileTimer);fileTimer=setTimeout(()=>filesPage(),150)}
  $('file-more').onclick=()=>{if(fileCursor!==null)filesPage(false)}
  async function reversePage(offset=0,fresh=false){
    const id=++reverseTicket
    reverseController?.abort()
    const controller=reverseController=new AbortController()
    const symbol=$('symbol').value.trim()
    const basis=!fresh&&reverseBasis?reverseBasis:{artifactId:$('artifact').value,module:$('module').value.trim(),
      ...(symbol?{symbol}:{})}
    reverseBasis=basis;reverseOffset=offset;reverseNext=null
    $('reverse-list').replaceChildren();$('reverse-status').textContent='取得中…'
    $('reverse-prev').disabled=$('reverse-next').disabled=true
    try{
      if(basis.symbol&&!validSignalName(basis.symbol))throw Error('モジュール内の信号名を指定してください。')
      const data=await post({operation:basis.symbol?'signal':'reverse',snapshotId:snapshot.snapshotId,
        profileId:snapshot.profileId,...basis,offset},controller.signal)
      if(id!==reverseTicket)return
      reverseNext=data.next
      $('reverse-status').textContent=basis.module+(basis.symbol?'.'+basis.symbol:'')+' · '+data.analysisLevel+
        ' · '+data.total+' 件 · 構文範囲のみ · '+reverseCoverageLabel(data.searchCoverage)+
        (data.diagnostics?.length?' · 診断 '+data.diagnostics.length+' 件':'')
      $('reverse-status').title=data.scope
      for(const row of data.items){
        const line=document.createElement('div'),b=document.createElement('button')
        b.textContent=row.symbol+' · L'+row.span.startLine+'–'+row.span.endLine
        b.onclick=async()=>{if(await close())window.dispatchEvent(new CustomEvent('sael:source-jump',
          {detail:{artifact:basis.artifactId,span:row.span,search:true}}))}
        line.append(b)
        const localName=row.symbol?.startsWith(basis.module+'.')?row.symbol.slice(basis.module.length+1):row.symbol
        if(!basis.symbol&&validSignalName(localName)){
          const narrow=document.createElement('button')
          narrow.textContent='この信号に絞る'
          narrow.onclick=()=>{$('symbol').value=localName;reversePage(0,true)}
          line.append(narrow)
        }
        line.append(document.createTextNode(' · '+reverseLinkLabel(row)))
        for(const link of row.links){
          const a=document.createElement('button')
          a.textContent=link.requirementId+' · '+link.traceId+' · '+link.reviewState
          a.onclick=()=>chooseTrace({id:link.traceId,to:{id:basis.artifactId}})
          line.append(a)
          if(link.statement){
            const details=document.createElement('details'),title=document.createElement('summary'),text=document.createElement('p')
            title.textContent=link.requirementId+' · '+(link.title||'要求本文')
            text.textContent=link.statement+(link.statementTruncated?'（一部省略）':'')
            details.append(title,text);line.append(details)
          }
        }
        if(row.linksTruncated)line.append(document.createTextNode(' · 関連の一部を省略'))
        $('reverse-list').append(line)
      }
      $('reverse-prev').disabled=!offset;$('reverse-next').disabled=reverseNext===null
    }catch(e){if(id===reverseTicket)$('reverse-status').textContent=e.message}
  }
  $('reverse').onsubmit=e=>{e.preventDefault();reversePage(0,true)}
  $('reverse').oninput=()=>{
    reverseController?.abort();reverseTicket++;reverseBasis=null;reverseNext=null
    $('reverse-list').replaceChildren()
    $('reverse-prev').disabled=$('reverse-next').disabled=true
    $('reverse-status').textContent='条件を変更しました。代入一覧を取得してください。'
  }
  $('reverse-prev').onclick=()=>reversePage(Math.max(0,reverseOffset-50))
  $('reverse-next').onclick=()=>{if(reverseNext!==null)reversePage(reverseNext)}
  function draftId(aspect){
    const c=current?.context
    return c?JSON.stringify([c.snapshotId,c.profileId,c.traceId,c.instance,aspect]):null
  }
  function remember(){
    const aspect=$('aspect').value,id=draftId(aspect)
    if(!id)return
    const base=current.judgments[aspect],state=$('state').value,reason=$('reason').value
    if(state===base.state&&reason===(base.freshness==='CURRENT'?base.reason:''))drafts.delete(id)
    else drafts.set(id,{state,reason,version:base.version,digest:current.context.traceDigest})
    updatePosition()
  }
  let closeDecision=null
  async function close(){
    if(busy||closeDecision)return false
    if(drafts.size||explicitDrafts.size){
      const prompt=closeDecision=document.createElement('dialog')
      prompt.className='decision-preview'
      prompt.setAttribute('aria-label','未記録の判断')
      prompt.innerHTML='<h3>未記録の判断・比較入力があります</h3><p>保持した入力はこの画面を開き直したときに再利用できます。再読込すると失われます。</p>'+
        '<button data-keep>保持して閉じる</button> <button data-discard>破棄して閉じる</button> <button data-cancel>取消</button>'
      dialog.append(prompt)
      const choice=await new Promise(resolve=>{
        const finish=value=>{prompt.close();resolve(value)}
        prompt.querySelector('[data-keep]').onclick=()=>finish('keep')
        prompt.querySelector('[data-discard]').onclick=()=>finish('discard')
        prompt.querySelector('[data-cancel]').onclick=()=>finish('cancel')
        prompt.addEventListener('cancel',event=>{event.preventDefault();finish('cancel')},{once:true})
        prompt.showModal()
      })
      prompt.remove();closeDecision=null
      if(choice==='cancel')return false
      if(choice==='discard'){drafts.clear();explicitDrafts.clear()}
    }
    dialog.close();return true
  }
  window.addEventListener('sael:permission-revoked',()=>{
    drafts.clear();explicitDrafts.clear()
    if(closeDecision)closeDecision.dispatchEvent(new Event('cancel',{cancelable:true}))
    if(dialog.open)dialog.close()
  })
  const labels={scope:'適用範囲',guard:'条件',effect:'効果',exception:'例外',priority:'優先',
    timing:'時間・観測',width:'幅・符号',clock_reset:'クロック・リセット'}
  function message(text){$('status').textContent=text}
  function clear(){
    readController?.abort()
    current=null;key=null;$('compare').hidden=true;$('compare').style.display='none'
    $('confirm').checked=false;$('save').disabled=$('save-next').disabled=true
    updatePosition()
  }
  async function post(body,signal){
    const r=await request('/api/v1/rtl-semantic-review',{method:'POST',signal,
      headers:{'Content-Type':'application/json','X-SAEL-Session':snapshot.session,'X-SAEL-Confirm':'yes'},
      body:JSON.stringify(body)})
    const data=await r.json()
    if(!r.ok)throw Error(data.message||'操作を完了できません。')
    return data.data
  }
  function updatePosition(){
    const trace=current?.context.traceId||$('trace').value.trim()
    const local=matches.findIndex(row=>row.id===trace)
    const index=local<0?-1:offset+local
    const unavailable=searching||busy||!$('instance').value.trim()
    $('trace-prev').disabled=unavailable||index<=0
    $('trace-next').disabled=unavailable||index<0||index+1>=total
    $('position').textContent=(index<0?'検索一覧から対象を選択':trace+' · '+(index+1)+' / '+total)+
      (drafts.size?' · 未記録 '+drafts.size+' 項目':'')
    for(const [i,b] of [...$('results').children].entries()){
      if(local===i)b.setAttribute('aria-current','true')
      else b.removeAttribute('aria-current')
    }
    $('save-next').disabled=$('save').disabled||$('trace-next').disabled
  }
  function chooseTrace(row){
    const changed=current&&current.context.rtl.artifactId!==row.to.id
    if(changed)$('instance').value=''
    $('trace').value=row.id;ticket++;clear()
    if($('instance').value.trim())return load()
    $('instance').focus()
    message((changed?'RTL ファイルが変わりました。':'')+'比較する instance path を指定してください。')
    return false
  }
  async function stepTrace(delta){
    const local=matches.findIndex(row=>row.id===$('trace').value.trim())
    if(searching||local<0)return false
    const index=offset+local+delta
    if(index<0||index>=total)return false
    const previous=ticket
    if(index<offset||index>=offset+matches.length){
      if(!await search(Math.floor(index/20)*20,searchScope)||previous!==ticket)return false
    }
    const row=matches[index-offset]
    if(!row)return false
    return chooseTrace(row)
  }
  $('trace-prev').onclick=()=>stepTrace(-1)
  $('trace-next').onclick=()=>stepTrace(1)
  async function search(start=0,scope={q:$('query').value.trim(),state:$('filter').value}){
    const id=++searchTicket
    searchController?.abort()
    const controller=searchController=new AbortController()
    searching=true;updatePosition()
    $('results').setAttribute('aria-busy','true')
    $('prev').disabled=$('next').disabled=true
    try{
      const params=new URLSearchParams({...scope,relation:'implemented_by',
        start:String(start),size:'20'})
      const r=await request('/api/browse/'+snapshot.snapshotId+'/review-traces?'+params,{signal:controller.signal})
      if(!r.ok)throw Error('Trace一覧を取得できません。')
      const page=await r.json()
      if(id!==searchTicket)return
      if(page.start!==start||!Array.isArray(page.items))throw Error('検索範囲を照合できません。')
      searchScope=scope;offset=start;matches=page.items;total=page.total;$('results').replaceChildren()
      for(const row of page.items){
        const b=document.createElement('button');b.textContent=row.id+' · '+row.from.id+' → '+row.to.id+' · '+row.reviewState
        b.onclick=()=>chooseTrace(row)
        $('results').append(b)
      }
      $('count').textContent=total?`${start+1}–${Math.min(start+20,total)} / ${total}`:'0'
      return true
    }catch(e){if(id===searchTicket)message(e.message);return false}
    finally{
      if(id===searchTicket){
        searching=false;$('results').removeAttribute('aria-busy')
        $('prev').disabled=!offset;$('next').disabled=offset+20>=total
        updatePosition()
      }
    }
  }
  function excerpts(parent,anchors,positionKey){
    if(!anchors.length)return
    const preview=document.createElement('pre')
    preview.style.cssText='white-space:pre-wrap;max-height:260px;overflow:auto'
    const nav=document.createElement('nav'),previous=document.createElement('button'),next=document.createElement('button'),position=document.createElement('span')
    previous.type=next.type='button';previous.textContent='前の範囲';next.textContent='次の範囲'
    nav.append(previous,position,next)
    let serial=0,controller=null,selected=null,start=0
    const lifetime=readController.signal
    lifetime.addEventListener('abort',()=>controller?.abort(),{once:true})
    async function show(a,first=a.span.startLine){
      controller?.abort();controller=new AbortController()
      const id=++serial,loadedTicket=ticket
      selected=a;start=first
      comparisonPositions.delete(positionKey);comparisonPositions.set(positionKey,{anchor:a.id,first})
      if(comparisonPositions.size>64)comparisonPositions.delete(comparisonPositions.keys().next().value)
      preview.textContent='取得中…'
      const s=a.span
      const endLine=Math.min(s.endLine,first+7)
      const endColumn=endLine===s.endLine?s.endColumn:1
      previous.disabled=first===s.startLine;next.disabled=endLine===s.endLine
      position.textContent='L'+first+'–'+endLine+' / L'+s.startLine+'–'+s.endLine
      try{
        const path=[a.artifactId,a.hash,first,first===s.startLine?s.startColumn:1,endLine,endColumn].join('/')
        const r=await request('/api/range/'+path,{signal:controller.signal})
        if(!r.ok)throw Error('原文範囲を取得できません。')
        const data=await r.json()
        if(id===serial&&loadedTicket===ticket&&!lifetime.aborted)
          preview.textContent=data.text
      }catch(e){if(id===serial&&loadedTicket===ticket&&!lifetime.aborted)preview.textContent=e.message}
    }
    const list=document.createElement('div')
    list.className='semantic-anchor-list'
    function renderAnchors(offset){
      list.replaceChildren()
      if(anchors.length>10){
        const page=document.createElement('nav')
        for(const [text,at] of [['前の根拠',offset-10],['次の根拠',offset+10]]){
          const step=document.createElement('button')
          step.type='button';step.textContent=text;step.disabled=at<0||at>=anchors.length
          step.onclick=()=>renderAnchors(at);page.append(step)
        }
        page.insertBefore(document.createTextNode((offset+1)+'–'+Math.min(offset+10,anchors.length)+' / '+anchors.length),page.lastChild)
        list.append(page)
      }
      for(const a of anchors.slice(offset,offset+10)){
        const select=document.createElement('button'),source=document.createElement('button')
        select.type=source.type='button'
        select.textContent='L'+a.span.startLine+'–'+a.span.endLine+' · '+a.id
        select.setAttribute('aria-pressed',String(a===selected))
        select.onclick=()=>{
          list.querySelector('[aria-pressed=true]')?.setAttribute('aria-pressed','false')
          select.setAttribute('aria-pressed','true')
          show(a)
        }
        source.textContent='原文へ';source.setAttribute('aria-label',a.id+' の原文へ')
        source.onclick=async()=>{if(await close())window.dispatchEvent(new CustomEvent('sael:source-jump',
          {detail:{artifact:a.artifactId,span:a.span,search:true}}))}
        const line=document.createElement('div');line.append(select,source);list.append(line)
      }
    }
    previous.onclick=()=>{if(selected)show(selected,Math.max(selected.span.startLine,start-7))}
    next.onclick=()=>{if(selected)show(selected,Math.min(selected.span.endLine,start+7))}
    const saved=comparisonPositions.get(positionKey)
    const anchor=anchors.find(a=>a.id===saved?.anchor)||anchors[0]
    parent.append(list,nav,preview);show(anchor,Math.max(anchor.span.startLine,Math.min(anchor.span.endLine,saved?.first??anchor.span.startLine)))
    renderAnchors(Math.floor(anchors.indexOf(anchor)/10)*10)
  }
  function unresolvedAspects(){
    return current?current.context.aspects.filter(aspect=>{
      const judgment=current.judgments[aspect]
      return judgment.freshness!=='CURRENT'||judgment.state!=='MATCH'
    }):[]
  }
  $('next-unresolved').onclick=()=>{
    if(!current||busy)return
    const aspects=current.context.aspects, index=aspects.indexOf($('aspect').value)
    const unresolved=new Set(unresolvedAspects())
    for(let step=1;step<=aspects.length;step++){
      const aspect=aspects[(index+step)%aspects.length]
      if(unresolved.has(aspect)){$('aspect').value=aspect;showAspect();return}
    }
  }
  function showAspect(){
    if(!current)return
    const axes=$('status-axes'),judgment=current.judgments[$('aspect').value]
    axes.replaceChildren()
    const headingAxes=document.createElement('strong');headingAxes.textContent='選択項目の状態';axes.append(headingAxes)
    const axisLabels={link:'対応関係',semantic:'意味判断',formal:'形式結果',execution:'実行結果',human:'人間判断'}
    for(const item of reviewStatusAxes(current.context,judgment)){
      const row=document.createElement('span');row.dataset.axis=item.axis
      row.textContent=axisLabels[item.axis]+' · '+item.value+'　';axes.append(row)
    }
    if(current.context.requirementExecution){
      const ctx=current.context, panel=document.createElement('details'), title=document.createElement('summary')
      title.textContent='要求単位の実行証跡 · '+ctx.requirement.id
      panel.append(title)
      const list=document.createElement('div'), more=document.createElement('button')
      more.type='button';more.textContent='チェックポイントを取得'
      let offset=0
      const base={snapshotId:ctx.snapshotId,profileId:ctx.profileId,traceId:ctx.traceId,instance:ctx.instance}
      more.onclick=async()=>{
        more.disabled=true
        try{
          const page=await post({...base,operation:'execution',offset})
          if(!panel.isConnected)return
          for(const item of page.items){
            const section=document.createElement('details'), heading=document.createElement('summary')
            heading.textContent=item.patternId+' / '+item.checkpointId+' · '+item.state+' · '+item.auditState
            section.append(heading)
            const records=document.createElement('div'), read=document.createElement('button')
            read.type='button';read.textContent='実行記録 '+item.recordCount+' 件を表示'
            let start=0
            read.onclick=async()=>{
              read.disabled=true
              try{
                const data=await post({...base,operation:'execution-records',patternId:item.patternId,
                  checkpointId:item.checkpointId,offset:start})
                if(!section.isConnected)return
                for(const record of data.items){
                  const line=document.createElement('pre');line.textContent=JSON.stringify(record,null,2);records.append(line)
                }
                if(data.next===null)read.remove()
                else{start=data.next;read.textContent='次の実行記録'}
              }catch(error){records.textContent=error.message}
              finally{read.disabled=false}
            }
            section.append(records,read);list.append(section)
          }
          if(page.next===null)more.remove()
          else{offset=page.next;more.textContent='次のチェックポイント'}
        }catch(error){list.textContent=error.message}
        finally{more.disabled=false}
      }
      panel.append(list,more);axes.append(panel)
    }
    if(judgment.freshness==='STALE'){
      const note=document.createElement('p');note.textContent='旧版の判断は現在の意味一致に使用できません。';axes.append(note)
    }
    const evidence=$('aspect-evidence'), rows=aspectRequirementEvidence(current.context.requirement,$('aspect').value)
    evidence.replaceChildren()
    const heading=document.createElement('strong');heading.textContent='選択項目の仕様根拠';evidence.append(heading)
    if(!rows.length){
      const note=document.createElement('p');note.textContent='構造化された根拠は未登録です。仕様原文と RTL を確認してください。';evidence.append(note)
    }
    for(const row of rows){
      const line=document.createElement('p')
      line.textContent=row.label+' · '+(typeof row.value==='string'?row.value:JSON.stringify(row.value))
      evidence.append(line)
    }
    const aspect=$('aspect').value, detail=document.createElement('details')
    const summary=document.createElement('summary');summary.textContent='明示値の比較候補'
    const spec=document.createElement('textarea'), rtl=document.createElement('textarea')
    spec.setAttribute('aria-label','仕様側の構造化値 JSON')
    rtl.setAttribute('aria-label','RTL側の構造化値 JSON')
    const fields=compareExplicitAspect(aspect,{},{}).map(r=>r.field)
    const empty=Object.fromEntries(fields.map(f=>[f,null]))
    const recorded=explicitRequirementValues(aspect,current.context.requirement)
    spec.value=JSON.stringify(Object.fromEntries(fields.map(f=>[f,recorded[f]??null])),null,2)
    rtl.value=JSON.stringify(empty,null,2)
    const draftKey=JSON.stringify([current.context.snapshotId,current.context.profileId,current.context.traceId,
      current.context.traceDigest,current.context.instance,aspect])
    const saved=explicitDrafts.get(draftKey)
    if(saved){spec.value=saved.spec;rtl.value=saved.rtl;detail.open=true}
    spec.maxLength=rtl.maxLength=12000
    const button=document.createElement('button');button.type='button';button.textContent='比較する'
    const result=document.createElement('div');result.setAttribute('role','status')
    const rememberComparison=()=>{
      explicitDrafts.delete(draftKey)
      explicitDrafts.set(draftKey,{spec:spec.value,rtl:rtl.value})
      while(explicitDrafts.size>128)explicitDrafts.delete(explicitDrafts.keys().next().value)
      result.replaceChildren()
    }
    spec.oninput=rtl.oninput=rememberComparison
    button.onclick=()=>{
      try{
        const rows=compareExplicitAspect(aspect,JSON.parse(spec.value),JSON.parse(rtl.value))
        result.replaceChildren()
        for(const row of rows){
          const line=document.createElement('p')
          line.textContent=row.field+' · '+row.state+' · '+JSON.stringify(row.left)+' / '+JSON.stringify(row.right)
          result.append(line)
        }
      }catch{result.textContent='JSON を確認してください。'}
    }
    const note=document.createElement('p');note.textContent='仕様側は選択した要求の明示項目を表示します。RTL値は原文を確認して入力してください。比較候補は意味証明や承認を更新しません。'
    detail.append(summary,note,spec,rtl,button,result);evidence.append(detail)
    const unresolved=unresolvedAspects()
    $('aspect-progress').textContent='一致未確認 '+unresolved.length+' / '+current.context.aspects.length
    $('next-unresolved').disabled=!unresolved.length
    preferredAspect=$('aspect').value
    const j=current.judgments[$('aspect').value]
    const draft=drafts.get(draftId($('aspect').value))
    const conflict=draft&&(draft.version!==j.version||draft.digest!==current.context.traceDigest)
    $('conflict').hidden=!conflict
    $('state').disabled=$('reason').disabled=$('confirm').disabled=!!conflict
    $('conflict-text').textContent=conflict?'下書きの作成後に根拠または判断が更新されました。下書きの版 '+draft.version+
      ' / 現在の版 '+j.version+' · '+j.state+' · '+(j.reason||'理由未記録'):''
    $('state').value=draft?.state||j.state;$('reason').value=draft?.reason??(j.freshness==='CURRENT'?j.reason:'')
    $('confirm').checked=false;key=null;updateSave()
    message('関連 '+current.context.linkState+' · '+$('aspect').value+' · '+j.freshness+' · 版 '+j.version+
      ' · 形式検査と実行結果は別に確認してください。')
  }
  function updateSave(){
    $('save').disabled=busy||!current||!$('conflict').hidden||current.context.linkState!=='LINKED'||!$('confirm').checked||!$('reason').value.trim()||
      ($('state').value==='MATCH'&&current.context.instanceEvidence.status!=='PATH_RESOLVED')
    updatePosition()
  }
  $('use-current').onclick=()=>{
    drafts.delete(draftId($('aspect').value));showAspect()
  }
  $('reapply').onclick=()=>{remember();showAspect()}
  async function load(){
    const id=++ticket;clear()
    const controller=readController=new AbortController()
    const traceId=$('trace').value.trim(),instance=$('instance').value.trim()
    message('比較を取得中…')
    try{
      const result=await post({operation:'read',snapshotId:snapshot.snapshotId,profileId:snapshot.profileId,traceId,instance},controller.signal)
      if(id!==ticket||controller.signal.aborted)return false
      const ctx=result.context
      if(ctx.snapshotId!==snapshot.snapshotId||ctx.profileId!==snapshot.profileId||ctx.traceId!==traceId||ctx.instance!==instance)
        throw Error('比較対象の版、プロファイル、Trace または instance が一致しません。')
      current=result
      $('spec').replaceChildren();$('rtl').replaceChildren()
      const p=document.createElement('p');p.textContent=ctx.requirement.id+' · '+ctx.requirement.title+'\n'+ctx.requirement.statement
      $('spec').append(p)
      const acceptance=document.createElement('section')
      acceptance.setAttribute('aria-label','受入条件')
      for(const item of ctx.requirement.acceptance||[]){
        const row=document.createElement('p')
        row.textContent=item.id+' · '+(item.text??item.statement??item.expected??'')
        if(item.id===ctx.requirement.selectedFieldId){row.setAttribute('aria-current','true');row.style.borderLeft='3px solid var(--a)'}
        acceptance.append(row)
      }
      $('spec').append(acceptance)
      const comparisonKey=JSON.stringify([ctx.snapshotId,ctx.profileId,ctx.traceId,ctx.traceDigest,ctx.instance])
      excerpts($('spec'),ctx.requirement.anchors,comparisonKey+':spec')
      const r=document.createElement('p');r.textContent=ctx.rtl.path+' · '+ctx.rtl.hash.slice(0,12)+' · '+ctx.instance+
        ' · '+ctx.instanceEvidence.status
      $('rtl').append(r)
      const evidence=document.createElement('details'),summary=document.createElement('summary'),body=document.createElement('pre')
      summary.textContent='経路検査の根拠';body.textContent=JSON.stringify(ctx.instanceEvidence,null,2)
      evidence.append(summary,body);$('rtl').append(evidence)
      $('state').querySelector('option[value="MATCH"]').disabled=ctx.instanceEvidence.status!=='PATH_RESOLVED'
      excerpts($('rtl'),ctx.rtl.anchors.map(a=>({...a,artifactId:ctx.rtl.artifactId,hash:ctx.rtl.hash})),comparisonKey+':rtl')
      $('aspect').replaceChildren(...ctx.aspects.map(a=>new Option(labels[a]||a,a)))
      for(const option of $('aspect').options){
        const judgment=result.judgments[option.value]
        option.textContent+=' · '+judgment.state+(judgment.freshness==='STALE'?' (旧版)':'')
      }
      if(ctx.aspects.includes(preferredAspect))$('aspect').value=preferredAspect
      $('compare').hidden=false;$('compare').style.display='block';showAspect()
      return true
    }catch(e){if(id===ticket){clear();message(e.message)}return false}
  }
  $('search').onsubmit=e=>{e.preventDefault();search()}
  $('filter').onchange=()=>search()
  $('prev').onclick=()=>search(Math.max(0,offset-20),searchScope)
  $('next').onclick=()=>{if(offset+20<total)search(offset+20,searchScope)}
  $('open').onsubmit=e=>{e.preventDefault();load()}
  for(const name of ['trace','instance'])$(name).oninput=()=>{ticket++;clear();message('比較対象を変更しました。比較を開いてください。')}
  $('aspect').onchange=showAspect
  for(const [button,pane] of [['go-spec','spec'],['go-rtl','rtl']]){
    $(pane).tabIndex=-1
    $(button).onclick=()=>{$(pane).scrollIntoView({block:'nearest'});$(pane).focus({preventScroll:true})}
  }
  $('judge').oninput=e=>{
    if(e.target!==$('confirm')&&e.target!==$('aspect')){$('confirm').checked=false;key=null;remember()}
    updateSave()
  }
  $('judge').onsubmit=async e=>{
    e.preventDefault();if($('save').disabled||busy)return
    const advance=e.submitter===$('save-next')
    if(advance&&$('save-next').disabled)return
    const ctx=current.context,aspect=$('aspect').value
    const judgment={snapshotId:ctx.snapshotId,profileId:ctx.profileId,traceId:ctx.traceId,instance:ctx.instance,
      traceDigest:ctx.traceDigest,aspect,state:$('state').value,reason:$('reason').value,
      version:current.judgments[aspect].version,key:key||crypto.randomUUID()}
    key=judgment.key;busy=true;dialog.inert=true;updateSave()
    try{
      let saved
      try{saved=await post({operation:'write',judgment})}
      catch(error){
        // The server may have committed before the response was lost. Keep
        // the same key and draft unless the exact receipt can be confirmed.
        let result=null
        try{result=await post({operation:'read',snapshotId:ctx.snapshotId,profileId:ctx.profileId,
          traceId:ctx.traceId,instance:ctx.instance})}catch{}
        if(result?.context?.snapshotId!==ctx.snapshotId||result?.context?.profileId!==ctx.profileId||
          result?.context?.traceId!==ctx.traceId||!matchesJudgmentReceipt(result?.judgments?.[aspect],judgment))
          throw Error(error.message+' · 保存結果は未確認です。同じ判断の再試行では同じ要求IDを使用します。')
        saved=result.judgments[aspect]
      }
      drafts.delete(draftId(aspect))
      const receipt='判断を記録しました。'+ctx.traceId+' · '+aspect+' · 版 '+saved.version
      const refreshed=advance?await stepTrace(1):await load()
      message(receipt+' / '+(refreshed?(advance?'次の関連付けを表示しています。':'記録を再取得しました。'):
        '比較の更新を確認してください。'+$('status').textContent))
    }
    catch(error){message(error.message+' · 必要なら比較を開き直してください。')}
    finally{busy=false;dialog.inert=false;updateSave()}
  }
  $('close').onclick=close
  dialog.addEventListener('cancel',e=>{e.preventDefault();close()})
  dialog.addEventListener('close',()=>{
    ticket++;searchTicket++;reverseTicket++;searchController?.abort();reverseController?.abort();searching=false
    matches=[];offset=total=0;$('results').replaceChildren();$('count').textContent=''
    clear();clearTimeout(fileTimer)
  })
  button.onclick=()=>{
    $('query').value=getRequirement()||'';dialog.showModal();search();filesPage()
  }
}
