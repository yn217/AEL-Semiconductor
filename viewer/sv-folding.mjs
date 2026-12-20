// Fold only design units whose boundaries were resolved by the Core index.
export function setupSvFolding({button,getView,request,session,jump}){
  const folded=new Map(),pages=new Map()
  let controller=null, generation=0,enabled=false
  button.onclick=()=>{
    enabled=!enabled
    button.setAttribute('aria-pressed',String(enabled))
    if(!enabled)folded.clear()
    refresh(getView(),null)
  }
  const fileKey=view=>view.art+'/'+view.hash
  function reveal(view,line){
    const ranges=folded.get(fileKey(view))
    if(!ranges||!line)return
    for(const [start,end] of ranges)if(start<line&&line<=end)ranges.delete(start)
  }
  function refresh(view,requested){
    const ticket=++generation
    controller?.abort()
    const pane=document.getElementById('rtl')
    pane.classList.toggle('sv-fold-enabled',enabled&&!!view&&view.file.artifactKind==='rtl'&&!view.archiveFile)
    for(const row of pane.querySelectorAll('.sv-fold-hidden'))row.classList.remove('sv-fold-hidden')
    for(const button of pane.querySelectorAll('.sv-fold-control'))button.remove()
    if(!enabled||!view||view.archiveFile||view.file.artifactKind!=='rtl')return
    reveal(view,requested)
    const key=fileKey(view), first=view.first,last=first+view.rows.length-1
    if(last<first)return
    const pageKey=key+'/'+first+'/'+last
    function apply(items){
      if(ticket!==generation||getView()!==view)return
      let ranges=folded.get(key)
      if(!ranges){ranges=new Map();folded.set(key,ranges)}
      const rows=[...pane.querySelectorAll('[data-source-line]')]
      const byLine=new Map(rows.map(row=>[Number(row.dataset.sourceLine),row]))
      function paint(){
        const ordered=[...ranges].sort((a,b)=>a[0]-b[0])
        let next=0, end=0
        for(const row of rows){
          const line=Number(row.dataset.sourceLine)
          while(next<ordered.length&&ordered[next][0]<line)end=Math.max(end,ordered[next++][1])
          row.classList.toggle('sv-fold-hidden',line<=end)
        }
        for(const button of pane.querySelectorAll('.sv-fold-toggle')){
          const start=Number(button.dataset.foldLine), closed=ranges.has(start)
          button.textContent=closed?'▸':'▾';button.setAttribute('aria-expanded',String(!closed))
          button.title=closed?'設計単位を展開':'設計単位を折り畳む'
        }
        for(const skip of pane.querySelectorAll('.sv-fold-skip'))skip.hidden=!ranges.has(Number(skip.dataset.foldLine))
        pane.dispatchEvent(new Event('sv-fold-changed',{bubbles:true}))
      }
      for(const item of items){
        const row=byLine.get(item.line)
        if(!row)continue
        const button=document.createElement('button')
        button.type='button';button.className='sv-fold-control sv-fold-toggle';button.dataset.foldLine=item.line
        button.setAttribute('aria-label',item.name+' の折り畳み')
        button.onclick=event=>{
          event.stopPropagation()
          if(ranges.has(item.line))ranges.delete(item.line);else ranges.set(item.line,item.endLine)
          paint()
        }
        row.prepend(button)
        if(item.endLine>last&&item.endLine<view.file.lines){
          const skip=document.createElement('button')
          skip.type='button';skip.className='sv-fold-control sv-fold-skip';skip.textContent='単位の次へ'
          skip.dataset.foldLine=item.line
          skip.onclick=event=>{event.stopPropagation();jump(item.endLine+1)}
          row.append(skip)
        }
      }
      paint()
    }
    if(pages.has(pageKey)){apply(pages.get(pageKey));return}
    const active=controller=new AbortController()
    const tasks=[]
    for(let start=first;start<=last;start+=192){
      const query=new URLSearchParams({artifact:view.art,hash:view.hash,first:String(start),last:String(Math.min(last,start+191))})
      tasks.push(request('/api/v1/sv-fold-window?'+query,{signal:active.signal,headers:{'X-SAEL-Session':session()||''}})
        .then(r=>{if(!r.ok)throw Error('Fold boundaries unavailable');return r.json()}))
    }
    Promise.all(tasks).then(results=>{
        if(active.signal.aborted)return
        const items=results.flatMap(page=>page.items)
        if(!items||active.signal.aborted)return
        pages.set(pageKey,items)
        while(pages.size>32)pages.delete(pages.keys().next().value)
        apply(items)
      }).catch(()=>{})
  }
  return {refresh}
}
