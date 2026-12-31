import {sourcePage,contextKey} from './engineering-context.mjs'
import {axisCells,renderJudgmentWorkbench} from '../judgment/judgment-workbench.mjs'
import {mountComparisonLayout} from './comparison-layout.mjs'

const AXIS_NAMES={specDefinition:'仕様定義',rtlCorrespondence:'RTL対応',semanticMatch:'意味一致',
  verificationPattern:'検証パタン',checker:'Checker',executionState:'実行',result:'結果',
  evidenceFreshness:'証跡鮮度',humanApproval:'人間承認'}
const PRIORITY={critical:0,error:1,warning:2,unknown:3,info:4}

// Requirement-level traces identify a set of RTL anchors. Only a single
// unambiguous specification range can be displayed as their comparison.
export function buildComparisonContext({snapshotId,profileId,requirementId,instance,condition,
  specAnchors=[],traces=[],resolve=()=>null,truncated=false}){
  const pairs=[],warnings=[]
  if(truncated)warnings.push({severity:'warning',message:'対応範囲の表示上限に達しました。'})
  if(specAnchors.length!==1)warnings.push({severity:'warning',message:'仕様原文の対応範囲を一意に確定できません。'})
  let approved=false
  for(const trace of traces){
    if(trace?.from?.id!==requirementId||trace.relation!=='implemented_by')continue
    if(Array.isArray(trace.scope)&&trace.scope.length&&!trace.scope.includes(profileId))continue
    if(trace.reviewState==='stale'){
      warnings.push({severity:'warning',message:trace.id+' の関連付けは失効しています。'});continue
    }
    if(!['approved','proposed'].includes(trace.reviewState))continue
    if(trace.reviewState==='proposed')warnings.push({severity:'warning',message:trace.id+' は未承認の候補です。'})
    else approved=true
    if(specAnchors.length!==1)continue
    for(const ref of trace.anchors||[]){
      const rtl=resolve(ref.anchorId)
      if(rtl)pairs.push({id:trace.id+'-'+ref.anchorId,traceId:trace.id,reviewState:trace.reviewState,spec:specAnchors[0],rtl})
      if(pairs.length>=256){warnings.push({severity:'warning',message:'対応範囲を256件まで表示しています。'});break}
    }
    if(pairs.length>=256)break
  }
  return {snapshotId,profileId,requirementId,instance,condition,pairs,warnings,
    axes:approved?{rtlCorrespondence:'present'}:{}}
}

// Pair membership must be supplied by the project. Similar text is never
// converted into a correspondence or a passing judgment.
export function comparisonModel(context){
  const rawPairs=(context?.pairs||[]).filter(p=>p&&typeof p.id==='string')
  const counts=new Map()
  for(const p of rawPairs)counts.set(p.id,(counts.get(p.id)||0)+1)
  const pairs=rawPairs.filter(p=>counts.get(p.id)===1)
  const axes=axisCells(context?.axes).map(a=>({...a,label:AXIS_NAMES[a.axis]}))
  const messages=[...(context?.warnings||[])]
  if(pairs.length!==rawPairs.length)messages.push({severity:'error',message:'対応IDが重複しています。該当する対応は表示しません。'})
  if(axes.some(a=>a.invalid))messages.push({severity:'warning',message:'判断軸に不整合または失効した証跡があります。結果を再確認してください。'})
  const warnings=messages.filter(w=>w&&typeof w.message==='string')
    .map((w,i)=>({...w,order:i,rank:PRIORITY[w.severity]??3}))
    .sort((a,b)=>a.rank-b.rank||a.order-b.order)
  return {pairs,warnings,axes}
}

export function comparisonShortcut(event){
  if(event.defaultPrevented||event.isComposing||event.keyCode===229||event.getModifierState?.('AltGraph')||
    !event.ctrlKey||!event.altKey||event.shiftKey||event.metaKey)return 0
  const tag=event.target?.tagName?.toLowerCase()
  if(['input','textarea','select'].includes(tag)||event.target?.isContentEditable)return 0
  return event.key==='ArrowDown'?1:event.key==='ArrowUp'?-1:0
}

// Keep the highest-priority finding visible on every page of a dense review.
export function warningPageModel(warnings,page=0){
  const important=warnings.filter(w=>w.rank<=1)
  const pinned=important[0]||null
  const rest=pinned?warnings.filter(w=>w!==pinned):warnings
  const pages=Math.max(1,Math.ceil(rest.length/30))
  const index=Math.max(0,Math.min(page,pages-1))
  return {pinned,importantCount:important.length,pages,index,items:rest.slice(index*30,(index+1)*30)}
}

export function mountComparisonFocus(host,{request,sessionId='',jumpPair=()=>{},jumpEvidence=()=>{}}){
  const doc=host.ownerDocument,css=doc.createElement('link')
  css.rel='stylesheet';css.href=new URL('./comparison-focus.css',import.meta.url).href;doc.head.append(css)
  const panel=doc.createElement('section');panel.className='comparison-focus'
  panel.setAttribute('aria-label','比較対象と判断根拠')
  panel.innerHTML=`<header><strong data-title>比較対象</strong><span data-version></span></header>
    <div data-warnings aria-label="優先確認事項"></div>
    <nav aria-label="対応範囲の移動"><button type="button" data-prev>前の対応</button>
      <span data-count></span><button type="button" data-next>次の対応</button>
      <button type="button" data-reveal>比較ペインへ</button></nav>
    <p data-pair-state aria-live="polite"></p>
    <div class="comparison-focus-sources">
      <section><strong>仕様原文</strong><p data-spec-label></p><pre data-spec></pre><button type="button" data-spec-jump>仕様へ</button></section>
      <section><strong>比較先</strong><p data-rtl-label></p><pre data-rtl></pre><button type="button" data-rtl-jump>比較先へ</button></section>
    </div>
    <section aria-label="主要な判断状態"><strong>主要な判断状態</strong><dl data-status-summary></dl></section>
    <details><summary>すべての判断軸と確認状態</summary><div data-judgment></div></details>
    <small>対応範囲の表示は意味一致や実行合格を示しません。Ctrl+Alt+↑/↓ で対応範囲を移動します。</small>`
  host.append(panel)
  const $=name=>panel.querySelector('[data-'+name+']')
  const make=(tag,text)=>{const n=doc.createElement(tag);n.textContent=text;return n}
  const sources=panel.querySelector('.comparison-focus-sources')
  const layout=mountComparisonLayout(doc,sources,[...sources.children],{layoutKey:'comparison-focus'})
  const layoutHint=make('small','')
  layout.controls.append(layoutHint)
  // Suggest an alternate layout on narrow screens without moving the user's
  // comparison or discarding its scroll positions.
  const sizeObserver=typeof ResizeObserver==='function'?new ResizeObserver(()=>{
    layoutHint.textContent=sources.getBoundingClientRect().width<568&&layout.split==='horizontal'
      ?'幅が狭いため上下分割を推奨します。':''
  }):null
  sizeObserver?.observe(sources)
  layout.controls.addEventListener('click',()=>{
    layoutHint.textContent=sources.getBoundingClientRect().width<568&&layout.split==='horizontal'
      ?'幅が狭いため上下分割を推奨します。':''
  })
  let context=null,model=comparisonModel(null),index=0,controller=null,serial=0,disposed=false,warningPage=0
  const pagers={}
  for(const side of ['spec','rtl']){
    const nav=make('nav',''),prev=make('button','前の行'),next=make('button','次の行'),position=make('span','')
    prev.type=next.type='button'
    nav.setAttribute('aria-label',side==='spec'?'仕様原文の行移動':'比較先の行移動')
    nav.append(prev,position,next);$(side).after(nav)
    pagers[side]={nav,prev,next,position}
  }
  function stop(){
    controller?.abort();controller=null;serial++
    for(const pager of Object.values(pagers)){pager.pending?.abort();pager.nav.hidden=true}
  }
  function drawWarnings(){
    const area=$('warnings');area.replaceChildren()
    if(!model.warnings.length){area.append(make('p','警告情報は未登録です。'));return}
    const page=warningPageModel(model.warnings,warningPage)
    warningPage=page.index
    const count=make('p','優先確認事項 '+model.warnings.length+' 件 · 重大・エラー '+page.importantCount+' 件')
    area.append(count)
    for(const w of [page.pinned,...page.items].filter(Boolean)){
      const row=make('p',(w.severity||'unknown')+' · '+w.message)
      row.dataset.severity=w.severity||'unknown'
      if(w.anchor){const b=make('button','根拠へ');b.type='button';b.onclick=()=>jumpEvidence(w.anchor,context);row.append(b)}
      area.append(row)
    }
    if(page.pages>1){
      const prev=make('button','前の警告'),next=make('button','次の警告')
      prev.type=next.type='button';prev.disabled=warningPage===0
      next.disabled=warningPage+1>=page.pages
      prev.onclick=()=>{warningPage--;drawWarnings()}
      next.onclick=()=>{warningPage++;drawWarnings()}
      area.append(prev,make('span',(warningPage+1)+' / '+page.pages),next)
    }
  }
  function drawAxes(){
    const area=$('judgment'),summary=$('status-summary');area.replaceChildren();summary.replaceChildren()
    area.append(renderJudgmentWorkbench(doc,{axes:context?.axes||{},aiJudgment:context?.aiJudgment,
      truthTable:context?.truthTable,sequence:context?.sequence,matrix:context?.matrix,
      onNavigate:target=>{const anchor=target?.ref||target;if(anchor?.span)jumpEvidence(anchor,context)}}))
    for(const axis of model.axes){
      if(['specDefinition','semanticMatch','result'].includes(axis.axis)){
        const label=make('dt',axis.label),value=make('dd',axis.icon+' '+axis.text)
        value.dataset.color=axis.color;summary.append(label,value)
      }
    }
  }
  async function excerpt(anchor,side,owner,signal,id,batch,page=sourcePage(anchor)){
    const target=$(side),button=$(side+'-jump')
    $(side+'-label').textContent=anchor?([anchor.path||anchor.artifact,anchor.id].filter(Boolean).join(' · ')):'対応範囲未登録'
    button.disabled=!anchor?.span
    button.onclick=()=>{if(context===owner&&anchor)jumpEvidence(anchor,owner)}
    if(!page||!anchor?.artifact||!anchor?.hash){target.textContent='版固定の原文範囲を取得できません。';return}
    const pager=pagers[side]
    pager.nav.hidden=false
    pager.position.textContent=' L'+page.startLine+'–'+(page.endColumn===1?page.endLine-1:page.endLine)+' '
    pager.prev.disabled=page.previous===null;pager.next.disabled=page.next===null
    function navigate(first){
      if(first===null||id!==serial||context!==owner)return
      pager.pending?.abort()
      const pending=pager.pending=new AbortController()
      const p=sourcePage(anchor,first)
      const path=[anchor.artifact,anchor.hash,p.startLine,p.startColumn,p.endLine,p.endColumn].map(encodeURIComponent).join('/')
      const one=(async()=>{
        const response=await request('/api/range/'+path,{signal:pending.signal})
        if(!response.ok)throw Error('原文範囲を取得できません。')
        return {[side]:{status:'ok',text:(await response.json()).text}}
      })()
      excerpt(anchor,side,owner,pending.signal,id,one,p)
    }
    pager.prev.onclick=()=>navigate(page.previous)
    pager.next.onclick=()=>navigate(page.next)
    const ticket=pager.ticket=Symbol()
    target.scrollTop=0
    target.textContent='取得中…'
    try{
      const data=await batch
      const item=data[side]
      if(item?.status!=='ok')throw Error('原文範囲を取得できません。')
      if(!signal.aborted&&id===serial&&context===owner&&pager.ticket===ticket)target.textContent=item.text
    }catch(e){if(!signal.aborted&&id===serial&&pager.ticket===ticket)target.textContent=e.message}
  }
  function drawPair(){
    stop()
    const pair=model.pairs[index],owner=context
    $('count').textContent=pair?`${index+1} / ${model.pairs.length}`:'対応範囲なし'
    const state=pair?.reviewState==='approved'?'関連付け承認済み':pair?.reviewState==='proposed'?'関連付け未承認':'関連付け未確認'
    $('pair-state').textContent=pair?[state,pair.traceId,pair.association==='requirement'?'要求単位の対応（範囲間の直接対応は未確定）':null,'意味一致・検証結果は各判断軸を確認'].filter(Boolean).join(' · '):
      '比較できる対応範囲がありません。原文の対応付けを確認してください。'
    $('pair-state').dataset.state=pair?.reviewState||'unknown'
    $('prev').disabled=index===0;$('next').disabled=index+1>=model.pairs.length
    $('reveal').disabled=!pair
    $('reveal').onclick=()=>{if(context===owner&&pair)jumpPair(pair,owner)}
    if(!pair){
      for(const side of ['spec','rtl']){
        $(side+'-label').textContent='未登録';$(side).textContent='対応は未確認です。';$(side+'-jump').disabled=true
      }
      return
    }
    controller=new AbortController()
    const signal=controller.signal,id=++serial
    const ranges=[],sides=[]
    for(const side of ['spec','rtl']){
      const anchor=pair[side],page=sourcePage(anchor)
      if(!page||!anchor?.artifact||!anchor?.hash)continue
      sides.push(side)
      ranges.push({artifact:anchor.artifact,hash:anchor.hash,span:{
        startLine:page.startLine,startColumn:page.startColumn,endLine:page.endLine,endColumn:page.endColumn}})
    }
    const batch=(async()=>{
      if(!ranges.length)return {}
      const response=await request('/api/v1/source-range-batch',{method:'POST',signal,
        headers:{'Content-Type':'application/json','X-SAEL-Session':sessionId,'X-SAEL-Confirm':'yes'},
        body:JSON.stringify({snapshotId:owner.snapshotId,ranges})})
      if(!response.ok)throw Error('原文範囲を取得できません。版を確認してください。')
      const result=await response.json()
      if(result.snapshotId!==owner.snapshotId||!Array.isArray(result.items))throw Error('原文の版が一致しません。')
      return Object.fromEntries(result.items.filter(item=>sides[item.index]).map(item=>[sides[item.index],item]))
    })()
    excerpt(pair.spec,'spec',owner,signal,id,batch);excerpt(pair.rtl,'rtl',owner,signal,id,batch)
  }
  function move(delta){
    const n=index+delta
    if(n<0||n>=model.pairs.length)return false
    index=n;drawPair();return true
  }
  $('prev').onclick=()=>move(-1);$('next').onclick=()=>move(1)
  function keydown(e){
    const delta=comparisonShortcut(e)
    if(delta&&move(delta))e.preventDefault()
  }
  // Keyboard navigation is active only while focus is in this panel.
  panel.addEventListener('keydown',keydown)
  return {
    update(next,{incremental=false}={}){
      if(disposed)return
      const same=contextKey(context)===contextKey(next)&&context?.instance===next?.instance&&
        context?.condition===next?.condition
      const oldPair=same?model.pairs[index]:null,oldId=oldPair?.id
      // Keep the active source requests and keyboard focus when more pairs arrive.
      if(incremental&&same&&context&&next)Object.assign(context,next)
      else context=next||null
      model=comparisonModel(context)
      warningPage=0
      index=Math.max(0,model.pairs.findIndex(p=>p.id===oldId))
      $('title').textContent=context?.requirementId||'対象未選択'
      $('version').textContent=[context?.snapshotId,context?.profileId,context?.instance,context?.condition].filter(Boolean).join(' · ')
      drawWarnings();drawAxes()
      if(incremental&&same&&oldPair&&model.pairs[index]===oldPair){
        $('count').textContent=`${index+1} / ${model.pairs.length}`
        $('prev').disabled=index===0;$('next').disabled=index+1>=model.pairs.length
      }else drawPair()
    },
    destroy(){disposed=true;stop();sizeObserver?.disconnect();panel.removeEventListener('keydown',keydown);panel.remove();css.remove()}
  }
}
