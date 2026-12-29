import {searchArtifactPage} from '../../services/artifact-catalog.mjs'
import {mountComparisonLayout} from '../workflow/comparison-layout.mjs'
import {reverseCoverageLabel,reverseLinkLabel} from './rtl-signal-compare.mjs'
import {compareExplicitAspect} from './explicit-comparison.mjs'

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
  return [
    {axis:'link',value:context?.linkState||'UNLINKED'},
    {axis:'semantic',value:current?(judgment.state||'UNKNOWN'):'UNKNOWN'},
    {axis:'formal',value:'未関連付け'},
    {axis:'execution',value:'未関連付け'},
    {axis:'human',value:current&&judgment.version>0?'記録済み':'未記録'}
  ]
}

export function setupSemanticReview(button,{request,snapshot,getRequirement,catalog}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview'
  dialog.setAttribute('aria-label','RTL 意味レビュー')
  dialog.style.cssText='width:min(1050px,94vw);max-height:90vh;overflow:auto'
  dialog.innerHTML=`<header><strong>RTL 意味レビュー</strong><button data-close>閉じる</button></header>
    <p>関連付け承認と意味判断は独立しています。instance はComponentの経路検査と照合します。</p>
    <form data-search><label>Trace・要求検索 <input data-query maxlength="128"></label><button>検索</button></form>
    <div data-results></div><nav><button data-prev>前へ</button> <small data-count></small> <button data-next>次へ</button></nav>
    <form data-open><label>Trace ID <input data-trace required></label>
      <label>instance path <input data-instance required placeholder="top.u_fifo"></label><button>比較を開く</button></form>
    <details><summary>RTL から逆引き</summary>
      <p>選択moduleの構文上の代入を登録Traceと照合します。未対応表示は仕様不存在の証明ではありません。</p>
      <form data-reverse><label>RTL ファイル検索 <input data-file-query type="search"></label>
        <label>RTL <select data-artifact required></select></label><button type="button" data-file-more>検索の続きを表示</button>
        <label>module <input data-module required></label><button>代入一覧</button></form>
      <p data-reverse-status role="status"></p><div data-reverse-list></div>
      <button data-reverse-prev>前へ</button> <button data-reverse-next>次へ</button>
    </details>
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
      </form>
    </div>`
  document.body.append(dialog)
  const $=name=>dialog.querySelector('[data-'+name+']')
  mountComparisonLayout(document,$('panes'),[$('spec').parentElement,$('rtl').parentElement])
  let current=null, offset=0, total=0, ticket=0, searchTicket=0, key=null, busy=false
  const drafts=new Map(), comparisonPositions=new Map(), explicitDrafts=new Map()
  let preferredAspect=null
  let fileCursor=0,reverseOffset=0,reverseNext=null,reverseTicket=0,reverseBasis=null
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
    const basis=!fresh&&reverseBasis?reverseBasis:{artifactId:$('artifact').value,module:$('module').value.trim()}
    reverseBasis=basis;reverseOffset=offset;reverseNext=null
    $('reverse-list').replaceChildren();$('reverse-status').textContent='取得中…'
    $('reverse-prev').disabled=$('reverse-next').disabled=true
    try{
      const data=await post({operation:'reverse',snapshotId:snapshot.snapshotId,profileId:snapshot.profileId,...basis,offset})
      if(id!==reverseTicket)return
      reverseNext=data.next
      $('reverse-status').textContent=data.analysisLevel+' · '+data.total+' 件 · '+reverseCoverageLabel(data.searchCoverage)+' · '+data.scope+
        (data.diagnostics.length?' · 診断 '+data.diagnostics.length+' 件':'')
      for(const row of data.items){
        const line=document.createElement('div'),b=document.createElement('button')
        b.textContent=row.symbol+' · L'+row.span.startLine+'–'+row.span.endLine
        b.onclick=()=>{if(close())window.dispatchEvent(new CustomEvent('sael:source-jump',
          {detail:{artifact:basis.artifactId,span:row.span,search:true}}))}
        line.append(b)
        line.append(document.createTextNode(' · '+reverseLinkLabel(row)))
        for(const link of row.links){
          const a=document.createElement('button')
          a.textContent=link.requirementId+' · '+link.traceId+' · '+link.reviewState
          a.onclick=()=>{$('trace').value=link.traceId;clear();ticket++
            if($('instance').value.trim())load();else $('instance').focus()}
          line.append(a)
        }
        if(row.linksTruncated)line.append(document.createTextNode(' · 関連の一部を省略'))
        $('reverse-list').append(line)
      }
      $('reverse-prev').disabled=!offset;$('reverse-next').disabled=reverseNext===null
    }catch(e){if(id===reverseTicket)$('reverse-status').textContent=e.message}
  }
  $('reverse').onsubmit=e=>{e.preventDefault();reversePage(0,true)}
  $('reverse-prev').onclick=()=>reversePage(Math.max(0,reverseOffset-50))
  $('reverse-next').onclick=()=>{if(reverseNext!==null)reversePage(reverseNext)}
  function draftId(aspect){
    const c=current?.context
    return c?[c.snapshotId,c.profileId,c.traceId,c.instance,aspect].join('|'):null
  }
  function remember(){
    const aspect=$('aspect').value,id=draftId(aspect)
    if(!id)return
    const base=current.judgments[aspect],state=$('state').value,reason=$('reason').value
    if(state===base.state&&reason===(base.freshness==='CURRENT'?base.reason:''))drafts.delete(id)
    else drafts.set(id,{state,reason})
  }
  function close(){
    if(busy)return false
    if((drafts.size||explicitDrafts.size)&&!window.confirm('未記録の判断・比較入力を破棄して閉じますか？'))return false
    drafts.clear();explicitDrafts.clear();dialog.close();return true
  }
  const labels={scope:'適用範囲',guard:'条件',effect:'効果',exception:'例外',priority:'優先',
    timing:'時間・観測',width:'幅・符号',clock_reset:'クロック・リセット'}
  function message(text){$('status').textContent=text}
  function clear(){
    current=null;key=null;$('compare').hidden=true;$('compare').style.display='none'
    $('confirm').checked=false;$('save').disabled=true
  }
  async function post(body){
    const r=await request('/api/v1/rtl-semantic-review',{method:'POST',
      headers:{'Content-Type':'application/json','X-SAEL-Session':snapshot.session,'X-SAEL-Confirm':'yes'},
      body:JSON.stringify(body)})
    const data=await r.json()
    if(!r.ok)throw Error(data.message||'操作を完了できません。')
    return data.data
  }
  async function search(start=0){
    const id=++searchTicket
    offset=start;$('results').textContent='取得中…'
    try{
      const params=new URLSearchParams({q:$('query').value.trim(),state:'all',relation:'implemented_by',
        start:String(start),size:'20'})
      const r=await request('/api/browse/'+snapshot.snapshotId+'/review-traces?'+params)
      if(!r.ok)throw Error('Trace一覧を取得できません。')
      const page=await r.json()
      if(id!==searchTicket)return
      total=page.total;$('results').replaceChildren()
      for(const row of page.items){
        const b=document.createElement('button');b.textContent=row.id+' · '+row.from.id+' → '+row.to.id
        b.onclick=()=>{$('trace').value=row.id;clear();ticket++;$('instance').focus()}
        $('results').append(b)
      }
      $('count').textContent=total?`${start+1}–${Math.min(start+20,total)} / ${total}`:'0'
      $('prev').disabled=!start;$('next').disabled=start+20>=total
    }catch(e){if(id===searchTicket){$('results').textContent='';message(e.message)}}
  }
  function sourceButton(parent,anchor,label){
    const b=document.createElement('button');b.textContent=label
    b.onclick=()=>{if(close())window.dispatchEvent(new CustomEvent('sael:source-jump',
      {detail:{artifact:anchor.artifactId,span:anchor.span,search:true}}))}
    parent.append(b)
  }
  function excerpts(parent,anchors,positionKey){
    if(!anchors.length)return
    const preview=document.createElement('pre')
    preview.style.cssText='white-space:pre-wrap;max-height:260px;overflow:auto'
    const nav=document.createElement('nav'),previous=document.createElement('button'),next=document.createElement('button'),position=document.createElement('span')
    previous.type=next.type='button';previous.textContent='前の範囲';next.textContent='次の範囲'
    nav.append(previous,position,next)
    let serial=0,controller=null,selected=null,start=0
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
        if(id===serial&&loadedTicket===ticket)
          preview.textContent=data.text
      }catch(e){if(id===serial&&loadedTicket===ticket)preview.textContent=e.message}
    }
    for(const a of anchors){
      const b=document.createElement('button');b.type='button'
      b.textContent='L'+a.span.startLine+'–'+a.span.endLine+' を比較'
      b.onclick=()=>show(a);parent.append(b)
    }
    previous.onclick=()=>{if(selected)show(selected,Math.max(selected.span.startLine,start-7))}
    next.onclick=()=>{if(selected)show(selected,Math.min(selected.span.endLine,start+7))}
    const saved=comparisonPositions.get(positionKey)
    const anchor=anchors.find(a=>a.id===saved?.anchor)||anchors[0]
    parent.append(nav,preview);show(anchor,Math.max(anchor.span.startLine,Math.min(anchor.span.endLine,saved?.first??anchor.span.startLine)))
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
    spec.value=rtl.value=JSON.stringify(Object.fromEntries(fields.map(f=>[f,null])),null,2)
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
    const note=document.createElement('p');note.textContent='上に仕様値、下にRTL値を入力します。比較候補は意味証明や承認を更新しません。'
    detail.append(summary,note,spec,rtl,button,result);evidence.append(detail)
    const unresolved=unresolvedAspects()
    $('aspect-progress').textContent='一致未確認 '+unresolved.length+' / '+current.context.aspects.length
    $('next-unresolved').disabled=!unresolved.length
    preferredAspect=$('aspect').value
    const j=current.judgments[$('aspect').value]
    const draft=drafts.get(draftId($('aspect').value))
    $('state').value=draft?.state||j.state;$('reason').value=draft?.reason??(j.freshness==='CURRENT'?j.reason:'')
    $('confirm').checked=false;key=null;updateSave()
    message('関連 '+current.context.linkState+' · '+$('aspect').value+' · '+j.freshness+' · 版 '+j.version+
      ' · 形式検査と実行結果は別に確認してください。')
  }
  function updateSave(){
    $('save').disabled=busy||!current||current.context.linkState!=='LINKED'||!$('confirm').checked||!$('reason').value.trim()||
      ($('state').value==='MATCH'&&current.context.instanceEvidence.status!=='PATH_RESOLVED')
  }
  async function load(){
    const id=++ticket;clear()
    const traceId=$('trace').value.trim(),instance=$('instance').value.trim()
    message('比較を取得中…')
    try{
      const result=await post({operation:'read',snapshotId:snapshot.snapshotId,profileId:snapshot.profileId,traceId,instance})
      if(id!==ticket)return
      current=result
      const ctx=result.context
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
      for(const a of ctx.requirement.anchors)sourceButton($('spec'),a,a.id)
      const comparisonKey=JSON.stringify([ctx.snapshotId,ctx.profileId,ctx.traceId,ctx.instance])
      excerpts($('spec'),ctx.requirement.anchors,comparisonKey+':spec')
      const r=document.createElement('p');r.textContent=ctx.rtl.path+' · '+ctx.rtl.hash.slice(0,12)+' · '+ctx.instance+
        ' · '+ctx.instanceEvidence.status
      $('rtl').append(r)
      const evidence=document.createElement('details'),summary=document.createElement('summary'),body=document.createElement('pre')
      summary.textContent='経路検査の根拠';body.textContent=JSON.stringify(ctx.instanceEvidence,null,2)
      evidence.append(summary,body);$('rtl').append(evidence)
      $('state').querySelector('option[value="MATCH"]').disabled=ctx.instanceEvidence.status!=='PATH_RESOLVED'
      for(const a of ctx.rtl.anchors)sourceButton($('rtl'),{...a,artifactId:ctx.rtl.artifactId},
        'L'+a.span.startLine+'–'+a.span.endLine+' · '+a.id)
      excerpts($('rtl'),ctx.rtl.anchors.map(a=>({...a,artifactId:ctx.rtl.artifactId,hash:ctx.rtl.hash})),comparisonKey+':rtl')
      $('aspect').replaceChildren(...ctx.aspects.map(a=>new Option(labels[a]||a,a)))
      for(const option of $('aspect').options){
        const judgment=result.judgments[option.value]
        option.textContent+=' · '+judgment.state+(judgment.freshness==='STALE'?' (旧版)':'')
      }
      if(ctx.aspects.includes(preferredAspect))$('aspect').value=preferredAspect
      $('compare').hidden=false;$('compare').style.display='block';showAspect()
    }catch(e){if(id===ticket)message(e.message)}
  }
  $('search').onsubmit=e=>{e.preventDefault();search()}
  $('prev').onclick=()=>search(Math.max(0,offset-20))
  $('next').onclick=()=>{if(offset+20<total)search(offset+20)}
  $('open').onsubmit=e=>{e.preventDefault();load()}
  for(const name of ['trace','instance'])$(name).oninput=()=>{ticket++;clear()}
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
    const ctx=current.context,aspect=$('aspect').value
    const judgment={snapshotId:ctx.snapshotId,profileId:ctx.profileId,traceId:ctx.traceId,instance:ctx.instance,
      traceDigest:ctx.traceDigest,aspect,state:$('state').value,reason:$('reason').value,
      version:current.judgments[aspect].version,key:key||crypto.randomUUID()}
    key=judgment.key;busy=true;dialog.inert=true;updateSave()
    try{await post({operation:'write',judgment});drafts.delete(draftId(aspect));await load();message('判断を記録しました。')}
    catch(error){message(error.message+' · 必要なら比較を開き直してください。')}
    finally{busy=false;dialog.inert=false;updateSave()}
  }
  $('close').onclick=close
  dialog.addEventListener('cancel',e=>{e.preventDefault();close()})
  dialog.addEventListener('close',()=>{ticket++;searchTicket++;reverseTicket++;clear();clearTimeout(fileTimer)})
  button.onclick=()=>{
    $('query').value=getRequirement()||'';dialog.showModal();search();filesPage()
  }
}
