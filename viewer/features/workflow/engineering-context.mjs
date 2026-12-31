// Context dock for work in progress. All evidence and actions come from the
// current project selection. Navigation never changes review or execution state.
import {axisCells,AXIS_NAMES} from '../judgment/judgment-workbench.mjs'
export const WORK_AREAS=Object.freeze([
  ['review','仕様レビュー'],['extract','要求抽出'],['gap','仕様漏れ探索'],
  ['sequence','動作探索'],['rtl','RTL確認'],['verification','検証計画']
])

export function contextKey(context){
  return context ? JSON.stringify([context.snapshotId,context.profileId,context.requirementId]) : null
}

// Search only the loaded selection metadata. The scope is explicit so an empty
// result cannot be mistaken for a complete project or source-text search.
export function searchContextMetadata(context,query,offset=0,limit=50){
  if(!Number.isSafeInteger(offset)||offset<0||!Number.isSafeInteger(limit)||limit<1||limit>50)
    throw Error('Invalid search page')
  const term=String(query||'').normalize('NFKC').toLocaleLowerCase().trim()
  if(!context||!term)return {items:[],total:0,next:null}
  const entries=[{kind:'requirement',id:context.requirementId,label:context.title||context.requirementId,
    search:[context.requirementId,context.title,context.statement]}]
  for(const a of context.anchors||[])entries.push({kind:'anchor',id:a.id,label:a.path||a.id,ref:a,search:[a.id,a.path,a.artifact]})
  for(const l of context.links||[])entries.push({kind:'link',id:l.id,label:l.label||l.id,ref:l,search:[l.id,l.label,l.area]})
  const matches=entries.filter(e=>e.id&&e.search.some(v=>typeof v==='string'&&v.normalize('NFKC').toLocaleLowerCase().includes(term)))
  return {items:matches.slice(offset,offset+limit).map(({search,...entry})=>entry),total:matches.length,
    next:offset+limit<matches.length?offset+limit:null}
}

export function contextJudgmentAxes(context){
  // Registration of a pattern says nothing about its checker or execution.
  const axes=context?.patterns?.length?{verificationPattern:'present'}:{}
  return axisCells(axes).map(cell=>({...cell,label:AXIS_NAMES[cell.axis]}))
}

export function sourcePage(anchor,first=anchor?.span?.startLine){
  const s=anchor?.span
  if(!s||!Number.isSafeInteger(s.startLine)||!Number.isSafeInteger(s.endLine)||
     s.startLine<1||s.endLine<s.startLine||!Number.isSafeInteger(first)||
     first<s.startLine||first>s.endLine)return null
  // End coordinates are exclusive. The next page starts at the same boundary.
  const last=Math.min(s.endLine,first+8)
  const more=last<s.endLine||(last===first+8&&s.endColumn>1)
  return {startLine:first,startColumn:first===s.startLine?s.startColumn:1,endLine:last,
    endColumn:more?1:s.endColumn,previous:first>s.startLine?Math.max(s.startLine,first-8):null,
    next:more?last:null}
}

export function mountEngineeringContext(host,{request,openArea=()=>{},jumpSource=()=>{},onPin=()=>{}}){
  const doc=host.ownerDocument
  const css=doc.createElement('link')
  css.rel='stylesheet';css.href=new URL('./engineering-context.css',import.meta.url).href
  doc.head.append(css)
  const dock=doc.createElement('aside')
  dock.className='engineering-context'
  dock.setAttribute('aria-label','作業対象と根拠')
  dock.innerHTML=`<header><strong>作業対象と根拠</strong><button type="button" data-pin>固定</button></header>
    <p data-owner role="status">対象未選択</p>
    <nav data-areas aria-label="作業を開く"></nav>
    <section><strong>判断軸</strong><div data-axes></div><small>登録情報に基づく表示です。関連付けから意味一致や実行結果は判定しません。</small></section>
    <section><strong>選択対象を検索</strong><label>読み込み済みの要求・原文範囲・関連情報
      <input data-context-search type="search" maxlength="128"></label>
      <div data-search-results></div><nav><button type="button" data-search-prev>前へ</button>
      <span data-search-page></span><button type="button" data-search-next>次へ</button></nav></section>
    <section><strong>要求</strong><p data-statement tabindex="-1"></p></section>
    <section><strong>原文範囲</strong>
      <label>範囲を絞り込む <input data-filter type="search" placeholder="ID・ファイル"></label>
      <div data-anchors></div><nav><button type="button" data-prev>前の範囲</button>
      <span data-page></span><button type="button" data-next>次の範囲</button></nav>
      <pre data-excerpt tabindex="0"></pre><nav><button type="button" data-back>前の行</button>
      <button type="button" data-forward>次の行</button><button type="button" data-jump>原文へ</button></nav>
    </section><section><strong>関連の根拠</strong><div data-links></div></section>`
  host.append(dock)
  const $=name=>dock.querySelector('[data-'+name+']')
  const make=(tag,text)=>{const e=doc.createElement(tag);e.textContent=text;return e}
  let active=null,pinned=null,anchorIndex=0,filtered=[],first=null,controller=null,serial=0,disposed=false,filterTimer=0,linkPage=0
  let searchOffset=0
  const searchKeys=new WeakMap()
  function context(){return pinned||active}
  function stop(){controller?.abort();controller=null;serial++}
  function render(preferredAnchor=null){
    stop()
    const c=context()
    $('owner').textContent=c?c.requirementId+' · '+(c.title||'')+' · '+c.snapshotId+
      ' · profile '+(c.profileId||'不明')+
      (pinned?' · 固定中':''):'対象未選択'
    $('pin').disabled=!c
    $('pin').textContent=pinned?'固定を解除':'固定'
    $('statement').textContent=c?.statement||'要求本文は未取得です。'
    $('axes').replaceChildren(...contextJudgmentAxes(c).map(a=>make('p',a.label+' · '+a.text)))
    renderSearch()
    $('areas').replaceChildren()
    for(const [id,label] of WORK_AREAS){
      const b=make('button',label);b.type='button';b.disabled=!c
      b.onclick=()=>{if(context()===c)openArea(id,c)}
      $('areas').append(b)
    }
    renderLinks(c)
    filterAnchors(preferredAnchor)
  }
  function renderSearch(){
    const c=context(), query=$('context-search').value.trim(), page=searchContextMetadata(c,query,searchOffset)
    $('search-results').replaceChildren()
    $('search-page').textContent=query?`${page.total} 件 · ${page.total?searchOffset+1:0} から`:'検索語を入力してください。'
    $('search-prev').disabled=!query||searchOffset===0;$('search-next').disabled=page.next===null
    $('search-prev').onclick=()=>{searchOffset=Math.max(0,searchOffset-50);renderSearch()}
    $('search-next').onclick=()=>{if(page.next!==null){searchOffset=page.next;renderSearch()}}
    for(const hit of page.items){
      const b=make('button',hit.kind+' · '+hit.id+' · '+hit.label);b.type='button'
      b.onclick=()=>{
        if(context()!==c)return
        if(hit.kind==='anchor')jumpSource(hit.ref,c)
        else if(hit.kind==='link')openArea(hit.ref.area||'review',c,hit.ref)
        else $('statement').focus()
      }
      $('search-results').append(b)
    }
  }
  $('context-search').oninput=()=>{searchOffset=0;renderSearch()}
  function renderLinks(c){
    $('links').replaceChildren()
    const links=c?.links||[]
    for(const link of links.slice(linkPage*50,(linkPage+1)*50)){
      const b=make('button',link.label||link.id||'関連');b.type='button'
      b.onclick=()=>{if(context()===c)openArea(link.area||'review',c,link)}
      $('links').append(b)
    }
    if(links.length>50){
      const prev=make('button','前へ'),next=make('button','次へ')
      prev.type=next.type='button';prev.disabled=linkPage===0;next.disabled=(linkPage+1)*50>=links.length
      prev.onclick=()=>{if(linkPage>0){linkPage--;renderLinks(c)}}
      next.onclick=()=>{if((linkPage+1)*50<links.length){linkPage++;renderLinks(c)}}
      $('links').append(prev,make('span',(linkPage+1)+' / '+Math.ceil(links.length/50)),next)
    }
    if(!$('links').childElementCount)$('links').append(make('p','登録された関連根拠はありません。'))
  }
  function filterAnchors(preferredAnchor=null){
    clearTimeout(filterTimer)
    const q=$('filter').value.trim().toLowerCase()
    const anchors=context()?.anchors||[]
    filtered=q?anchors.filter(a=>{
      if(!searchKeys.has(a))searchKeys.set(a,[a.id,a.path,a.artifact].join(' ').toLowerCase())
      return searchKeys.get(a).includes(q)
    }):anchors
    anchorIndex=preferredAnchor?Math.max(0,filtered.findIndex(a=>a.id===preferredAnchor)):0
    first=null;renderAnchors()
  }
  function renderAnchors(){
    stop()
    const c=context(),a=filtered[anchorIndex]
    $('anchors').replaceChildren()
    if(a){
      const select=doc.createElement('select')
      select.setAttribute('aria-label','比較する原文範囲')
      // Render a bounded window even for requirements with thousands of anchors.
      const base=Math.floor(anchorIndex/50)*50
      for(let i=base;i<Math.min(base+50,filtered.length);i++){
        const option=make('option',(filtered[i].path||filtered[i].artifact||'')+' · '+filtered[i].id)
        option.value=String(i);select.append(option)
      }
      select.value=String(anchorIndex)
      select.onchange=()=>{anchorIndex=Number(select.value);first=null;renderAnchors()}
      $('anchors').append(select)
    }
    $('page').textContent=filtered.length?`${anchorIndex+1} / ${filtered.length}`:'0 / 0'
    $('prev').disabled=anchorIndex<=0;$('next').disabled=anchorIndex+1>=filtered.length
    $('jump').disabled=!a?.span
    $('excerpt').textContent=a?'取得中…':'原文範囲は未取得です。'
    $('back').disabled=$('forward').disabled=true
    if(a)loadExcerpt(a,first??a.span?.startLine,c)
  }
  async function loadExcerpt(a,line,c){
    const page=sourcePage(a,line)
    if(!page||!a.artifact||!a.hash){$('excerpt').textContent='版固定の原文範囲を取得できません。';return}
    first=line
    $('back').disabled=page.previous===null;$('forward').disabled=page.next===null
    $('back').onclick=()=>{if(page.previous!==null)movePage(a,page.previous,c)}
    $('forward').onclick=()=>{if(page.next!==null)movePage(a,page.next,c)}
    $('jump').onclick=()=>{if(context()===c)jumpSource(a,c)}
    controller=new AbortController()
    const signal=controller.signal,id=++serial
    const path=[a.artifact,a.hash,page.startLine,page.startColumn,page.endLine,page.endColumn]
      .map(encodeURIComponent).join('/')
    try{
      const r=await request('/api/range/'+path,{signal})
      if(!r.ok)throw Error('原文範囲を取得できません。')
      const data=await r.json()
      if(!signal.aborted&&id===serial&&context()===c)$('excerpt').textContent=data.text
    }catch(e){if(!signal.aborted&&id===serial)$('excerpt').textContent=e.message}
  }
  function movePage(a,line,c){stop();$('excerpt').textContent='取得中…';loadExcerpt(a,line,c)}
  $('prev').onclick=()=>{if(anchorIndex>0){anchorIndex--;first=null;renderAnchors()}}
  $('next').onclick=()=>{if(anchorIndex+1<filtered.length){anchorIndex++;first=null;renderAnchors()}}
  $('filter').oninput=()=>{clearTimeout(filterTimer);filterTimer=setTimeout(()=>filterAnchors(),120)}
  $('pin').onclick=()=>{
    pinned=pinned?null:active
    onPin(pinned);linkPage=0;$('filter').value='';render()
  }
  render()
  return {
    update(next){
      if(disposed)return
      if(pinned&&(pinned.snapshotId!==next?.snapshotId||pinned.profileId!==next?.profileId)){
        pinned=null;onPin(null)
      }
      const same=contextKey(active)===contextKey(next)
      const selected=same?filtered[anchorIndex]?.id:null
      if(!same){$('filter').value='';$('context-search').value='';searchOffset=0;linkPage=0}
      active=next||null
      if(!pinned)render(selected)
    },
    destroy(){disposed=true;clearTimeout(filterTimer);stop();dock.remove();css.remove()}
  }
}
