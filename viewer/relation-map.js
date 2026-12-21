// A bounded, on-demand view of indexed relationships. Edges correspond to
// requirement/anchor, requirement/pattern, or pattern/observed-by records.
export function setupRelationMap(){
  const dialog=document.createElement('dialog')
  dialog.className='relation-dialog'
  dialog.setAttribute('aria-label','関連マップ')
  dialog.innerHTML='<header><strong>関連マップ</strong><button data-close>閉じる</button></header>'+
    '<nav data-pages hidden><button data-prev>前へ</button><span data-position></span><button data-next>次へ</button></nav>'+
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
  let generation=0
  dialog.addEventListener?.('close',()=>generation++)
  return ({requirement,impact,patterns,observed,file,select,fetchTargets})=>{
    const pageSize=10, total=impact.targetCount??impact.targets.length
    const nav=dialog.querySelector('[data-pages]'), prev=dialog.querySelector('[data-prev]'), next=dialog.querySelector('[data-next]')
    let offset=0, cached={offset:impact.offset||0,targets:impact.targets}
    if(nav){nav.hidden=total<=pageSize;prev.onclick=()=>show(Math.max(0,offset-pageSize))
      next.onclick=()=>show(offset+pageSize)}
    async function show(start){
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
      const req=column('仕様'), rtl=column('RTL 範囲'), ver=column('検証パタン'), sva=column('SVA / checker')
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
      for(const {pattern:p,owner} of patterns.slice(0,8)){
        const node=card(ver,p.id,p.id,p.title+' · '+owner,owner);edges.push([root,node,true])
        for(const a of observed(p).slice(0,4)){
          let check=seen.get(a.id)
          if(!check&&svaCount<12){
            check=card(sva,a.id,(file(a.artifact)?.path||a.artifact)+' · L'+a.snapshot.span.startLine,a.id)
            seen.set(a.id,check);svaCount++
          }
          if(check)edges.push([node,check])
        }
      }
      dialog.querySelector('[data-note]').textContent='表示中の索引から '+rtlCount+' 範囲、'+Math.min(patterns.length,8)+
        ' パタン、'+svaCount+' 検証範囲を表示。全件と審査状態は関連バーで確認できます。'
      schedule()
    }
    if(!dialog.open)dialog.showModal()
    void show(0)
  }
}
