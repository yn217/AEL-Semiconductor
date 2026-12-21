// A bounded, on-demand view of indexed relationships. Edges correspond to
// requirement/anchor, requirement/pattern, or pattern/observed-by records.
export function setupRelationMap(){
  const dialog=document.createElement('dialog')
  dialog.className='relation-dialog'
  dialog.setAttribute('aria-label','関連マップ')
  dialog.innerHTML='<header><strong>関連マップ</strong><button data-close>閉じる</button></header>'+
    '<nav data-pages hidden><button data-prev>前へ</button><span data-position></span><button data-next>次へ</button></nav>'+
    '<nav data-pattern-pages hidden><label>パタンの要求 <select data-owner></select></label>'+
    '<button data-pattern-prev>前へ</button><span data-pattern-position></span><button data-pattern-next>次へ</button></nav>'+
    '<nav data-check-pages hidden><label>パタン <select data-check-pattern></select></label>'+
    '<label>観測点 <select data-check-field></select></label><button data-field-prev>前の観測点</button>'+
    '<button data-field-next>次の観測点</button><button data-check-prev>前へ</button>'+
    '<span data-check-position></span><button data-check-next>次へ</button></nav>'+
    '<p data-note role="status"></p><div class="relation-scroll"><div class="relation-canvas">'+
    '<svg aria-hidden="true"></svg><div data-columns></div></div></div>'
  document.body.append(dialog)
  dialog.querySelector('[data-close]').onclick=()=>dialog.close()
  let edges=[], frame=0, paths=[], lastWidth=0, lastHeight=0
  const canvas=dialog.querySelector('.relation-canvas'), svg=canvas.querySelector('svg')
  function draw(){
    frame=0
    if(!dialog.open)return
    const box=canvas.getBoundingClientRect(), ns='http://www.w3.org/2000/svg'
    // Read each card once before changing SVG attributes to avoid forced layout
    // for every edge when a card participates in several relationships.
    const width=canvas.offsetWidth,height=canvas.offsetHeight, rects=new Map()
    function rect(node){
      if(!rects.has(node))rects.set(node,node.getBoundingClientRect())
      return rects.get(node)
    }
    const geometry=edges.map(([from,to,viaTop])=>{
      const a=rect(from),b=rect(to)
      const x=a.right-box.left,y=(a.top+a.bottom)/2-box.top
      const u=b.left-box.left,v=(b.top+b.bottom)/2-box.top, mid=(x+u)/2
      if(viaTop){
        const start=(a.left+a.right)/2-box.left, top=a.top-box.top
        return `M${start} ${top} V6 H${u-12} V${v} H${u}`
      }
      return `M${x} ${y} C${mid} ${y} ${mid} ${v} ${u} ${v}`
    })
    if(width!==lastWidth){svg.setAttribute('width',width);lastWidth=width}
    if(height!==lastHeight){svg.setAttribute('height',height);lastHeight=height}
    for(let i=0;i<geometry.length;i++){
      let path=paths[i]
      if(!path){
        path=document.createElementNS(ns,'path')
        if(edges[i][2])path.setAttribute('class','cross-column')
        svg.append(path);paths.push(path)
      }
      if(path.getAttribute('d')!==geometry[i])path.setAttribute('d',geometry[i])
    }
  }
  function schedule(){if(!frame)frame=requestAnimationFrame(draw)}
  new ResizeObserver(schedule).observe(canvas)
  window.addEventListener('resize',schedule)
  let generation=0, instance=0
  dialog.addEventListener?.('close',()=>{generation++;instance++})
  return ({requirement,impact,patterns,observed,file,select,fetchTargets,patternOwners,fetchPatterns,fetchChecks})=>{
    const opened=++instance
    const pageSize=10, total=impact.targetCount??impact.targets.length
    const nav=dialog.querySelector('[data-pages]'), prev=dialog.querySelector('[data-prev]'), next=dialog.querySelector('[data-next]')
    let offset=0, requestedOffset=0, cached={offset:impact.offset||0,targets:impact.targets}
    const patternNav=dialog.querySelector('[data-pattern-pages]')
    let patternOffset=0, patternOwner=requirement.id, patternTicket=0, patternCache=null
    let shownPatterns=patterns.slice(0,8)
    const patternSize=4
    const checkNav=dialog.querySelector('[data-check-pages]')
    let checkPattern=null, checkField='', fieldOffset=0, checkOffset=0, checks=[], checkTotal=0, checkTicket=0
    function options(select,items,value){
      select.replaceChildren()
      for(const item of items){const option=document.createElement('option');option.value=item.id
        option.textContent=item.id;select.append(option)}
      select.value=value
    }
    function updateCheckFields(){
      const fields=checkPattern?.expected||[]
      fieldOffset=Math.floor(Math.max(0,fields.findIndex(f=>f.id===checkField))/50)*50
      const selector=dialog.querySelector('[data-check-field]')
      options(selector,fields.slice(fieldOffset,fieldOffset+50),checkField)
      dialog.querySelector('[data-field-prev]').disabled=fieldOffset===0
      dialog.querySelector('[data-field-next]').disabled=fieldOffset+50>=fields.length
      selector.onchange=()=>{checkField=selector.value;void showChecks(0)}
    }
    async function showChecks(start){
      const ticket=++checkTicket
      checks=[];checkOffset=start;checkTotal=0
      if(checkPattern&&checkField){
        try{const page=await fetchChecks(checkPattern.id,checkField,start)
          if(ticket!==checkTicket||opened!==instance||!dialog.open)return
          checks=page.items;checkTotal=page.total
        }catch(error){if(ticket===checkTicket)dialog.querySelector('[data-note]').textContent=error.message;return}
      }
      dialog.querySelector('[data-check-position]').textContent=(checkTotal?start+1:0)+'–'+Math.min(start+10,checkTotal)+' / '+checkTotal
      dialog.querySelector('[data-check-prev]').disabled=start===0
      dialog.querySelector('[data-check-next]').disabled=start+10>=checkTotal
      await show(requestedOffset)
    }
    function setupChecks(){
      if(!checkNav||!fetchChecks)return
      checkNav.hidden=!shownPatterns.length
      const selector=dialog.querySelector('[data-check-pattern]')
      checkPattern=shownPatterns[0]?.pattern||null
      checkField=checkPattern?.expected?.[0]?.id||''
      options(selector,shownPatterns.map(x=>x.pattern),checkPattern?.id||'')
      updateCheckFields()
      selector.onchange=()=>{checkPattern=shownPatterns.find(x=>x.pattern.id===selector.value)?.pattern||null
        checkField=checkPattern?.expected?.[0]?.id||'';updateCheckFields();void showChecks(0)}
      for(const [name,step] of [['prev',-50],['next',50]])dialog.querySelector('[data-field-'+name+']').onclick=()=>{
        const field=checkPattern?.expected?.[fieldOffset+step]
        if(field){checkField=field.id;updateCheckFields();void showChecks(0)}
      }
      dialog.querySelector('[data-check-prev]').onclick=()=>showChecks(Math.max(0,checkOffset-10))
      dialog.querySelector('[data-check-next]').onclick=()=>showChecks(checkOffset+10)
      void showChecks(0)
    }
    async function showPatterns(start){
      const ticket=++patternTicket
      ++checkTicket
      try{
        let page=patternCache
        if(!page||page.owner!==patternOwner||start<page.offset||Math.min(start+patternSize,page.total)>page.offset+page.items.length){
          page=await fetchPatterns(patternOwner,start)
          if(ticket!==patternTicket||opened!==instance||!dialog.open)return
          patternCache=page
        }
        if(ticket!==patternTicket||opened!==instance||!dialog.open)return
        patternOffset=start
        shownPatterns=page.items.slice(start-page.offset,start-page.offset+patternSize).map(pattern=>({pattern,owner:patternOwner}))
        dialog.querySelector('[data-pattern-position]').textContent=(page.total?start+1:0)+'–'+Math.min(start+patternSize,page.total)+' / '+page.total
        dialog.querySelector('[data-pattern-prev]').disabled=start===0
        dialog.querySelector('[data-pattern-next]').disabled=start+patternSize>=page.total
        setupChecks()
        await show(requestedOffset)
      }catch(error){if(ticket===patternTicket)dialog.querySelector('[data-note]').textContent=error.message}
    }
    if(patternNav&&fetchPatterns){
      patternNav.hidden=false
      const owner=dialog.querySelector('[data-owner]')
      owner.replaceChildren()
      for(const item of patternOwners||[requirement]){
        const option=document.createElement('option');option.value=item.id;option.textContent=item.id+' '+(item.title||'');owner.append(option)
      }
      owner.value=patternOwner
      owner.onchange=()=>{patternOwner=owner.value;patternCache=null;void showPatterns(0)}
      dialog.querySelector('[data-pattern-prev]').onclick=()=>showPatterns(Math.max(0,patternOffset-patternSize))
      dialog.querySelector('[data-pattern-next]').onclick=()=>showPatterns(patternOffset+patternSize)
    }else if(patternNav)patternNav.hidden=true
    if(checkNav)checkNav.hidden=true
    if(nav){nav.hidden=total<=pageSize;prev.onclick=()=>show(Math.max(0,offset-pageSize))
      next.onclick=()=>show(offset+pageSize)}
    async function show(start){
      requestedOffset=start
      const ticket=++generation
      let targets=impact.targets
      if(fetchTargets&&(start<cached.offset||start+Math.min(pageSize,total-start)>cached.offset+cached.targets.length)){
        if(nav){prev.disabled=true;next.disabled=true}
        dialog.querySelector('[data-note]').textContent='関連範囲を取得中…'
        try{const page=await fetchTargets(start);if(ticket!==generation)return
          cached=page
        }catch(error){if(ticket===generation){dialog.querySelector('[data-note]').textContent=error.message
          if(nav){prev.disabled=offset===0;next.disabled=offset+pageSize>=total}}return}
      }
      if(fetchTargets)targets=cached.targets.slice(start-cached.offset,start-cached.offset+pageSize)
      else targets=targets.slice(start,start+pageSize)
      if(ticket!==generation)return
      offset=start
      if(nav){dialog.querySelector('[data-position]').textContent=(total?start+1:0)+'–'+Math.min(start+pageSize,total)+' / '+total
        prev.disabled=start===0;next.disabled=start+pageSize>=total}
      const columns=dialog.querySelector('[data-columns]')
      columns.replaceChildren();edges=[]
      svg.replaceChildren();paths=[]
      function column(title){
        const col=document.createElement('section');col.className='relation-column'
        const heading=document.createElement('h3');heading.textContent=title;col.append(heading)
        columns.append(col);return col
      }
      function card(col,id,title,detail,owner=null){
        const b=document.createElement('button');b.className='relation-card'
        const strong=document.createElement('strong');strong.textContent=title
        const small=document.createElement('small');small.textContent=detail
        b.append(strong,small);col.append(b)
        b.onclick=()=>{dialog.close();select(id,owner)}
        return b
      }
      const req=column('仕様'), rtl=column('RTL 範囲'), ver=column('検証パタン'), sva=column('観測コード')
      const root=card(req,requirement.id,requirement.id,requirement.title)
      let rtlCount=0, svaCount=0
      for(const target of targets){
        const a=target.anchor
        if(!a?.valid)continue
        const ref=target.refs[0]
        const node=card(rtl,a.id,(file(a.artifact)?.path||a.artifact)+' · L'+a.snapshot.span.startLine,
          (ref?.ref.role||'')+' · '+(ref?.node.id||'')+' · '+a.id)
        edges.push([root,node]);rtlCount++
      }
      const seen=new Map()
      for(const {pattern:p,owner} of shownPatterns){
        const node=card(ver,p.id,p.id,p.title+' · '+owner,owner);edges.push([root,node,true])
        const anchors=fetchChecks?(checkPattern?.id===p.id?checks:[]):observed(p).slice(0,4)
        for(const a of anchors){
          let check=seen.get(a.id)
          if(!check&&(fetchChecks||svaCount<12)){
            check=card(sva,a.id,(file(a.artifact)?.path||a.artifact)+' · L'+a.snapshot.span.startLine,
              a.id+(fetchChecks?(a.linkApproved?' · 承認':' · 候補'):''))
            seen.set(a.id,check);svaCount++
          }
          if(check)edges.push([node,check])
        }
      }
      dialog.querySelector('[data-note]').textContent='表示中の索引から '+rtlCount+' 範囲、'+shownPatterns.length+
        ' パタン、'+svaCount+' 検証範囲を表示。全件と審査状態は関連バーで確認できます。'
      schedule()
    }
    if(!dialog.open)dialog.showModal()
    void show(0)
    if(fetchPatterns)void showPatterns(0)
  }
}
