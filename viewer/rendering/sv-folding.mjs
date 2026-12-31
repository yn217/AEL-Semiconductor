import {setFoldedSourceRows,readSourcePages} from '../features/spec-rtl/source-window.mjs'

// ranges: Map(start -> end) of closed folds hiding start+1..end. Opens only the
// folds containing `line`; an invalid line or an unfolded line changes nothing.
export function revealFoldedLine(ranges,line){
  const opened=[]
  if(!ranges||!Number.isSafeInteger(line)||line<1)return opened
  for(const [start,end] of [...ranges])if(start<line&&line<=end){ranges.delete(start);opened.push(start)}
  return opened
}

// Count mapped source lines in the loaded window only. A partial window
// cannot establish the total number of anchors in a design unit.
export function foldedMappedCounts(lines,start,end){
  let count=0,linked=0
  for(const row of lines){
    const line=Number(row.line)
    if(line<=start||line>end)continue
    if(row.mapped)count++
    if(row.linked)linked++
  }
  return {count,linked}
}

// Fold only design units whose boundaries were resolved by the Core index.
export function setupSvFolding({button,getView,request,session,jump}){
  const folded=new Map(),pages=new Map(),details=new Map()
  const status=document.createElement('div'), message=document.createElement('span'), retry=document.createElement('button')
  status.className='sv-fold-status';status.setAttribute('role','status');status.hidden=true
  retry.type='button';retry.textContent='折り畳みを再取得'
  status.append(message,retry)
  document.getElementById('rtl').before(status)
  retry.onclick=()=>refresh(getView(),null)
  let controller=null, generation=0,enabled=false
  button.onclick=()=>{
    enabled=!enabled
    button.setAttribute('aria-pressed',String(enabled))
    if(!enabled){folded.clear();details.clear()}
    refresh(getView(),null)
  }
  const fileKey=view=>view.art+'/'+view.hash
  function reveal(view,line){
    revealFoldedLine(folded.get(fileKey(view)),line)
  }
  function refresh(view,requested){
    const ticket=++generation
    controller?.abort()
    status.hidden=true
    const pane=document.getElementById('rtl')
    setFoldedSourceRows(pane,null)
    pane.classList.toggle('sv-fold-enabled',enabled&&!!view&&view.file.artifactKind==='rtl'&&!view.archiveFile)
    if(pane.classList.contains('sv-has-folded')){
      for(const row of pane.querySelectorAll('.sv-fold-hidden'))row.classList.remove('sv-fold-hidden')
      pane.classList.remove('sv-has-folded')
    }
    function clearControls(){
      if(!pane.classList.contains('sv-has-fold-controls'))return
      for(const button of pane.querySelectorAll('.sv-fold-control'))button.remove()
      pane.classList.remove('sv-has-fold-controls')
    }
    clearControls()
    if(!enabled||!view||view.archiveFile||view.file.artifactKind!=='rtl')return
    reveal(view,requested)
    const key=fileKey(view), first=view.first,last=first+view.rows.length-1
    if(last<first)return
    const pageKey=key+'/'+first+'/'+last
    function apply(items,detailItems=[]){
      if(ticket!==generation||getView()!==view)return
      clearControls()
      let ranges=folded.get(key)
      if(!ranges){ranges=new Map();folded.set(key,ranges)}
      const rows=[...pane.querySelectorAll('[data-source-line]')]
      const byLine=new Map(rows.map(row=>[Number(row.dataset.sourceLine),row]))
      const toggles=[],skips=[]
      const mappedLines=rows.map(row=>({line:Number(row.dataset.sourceLine),
        mapped:row.dataset.hit==='1',linked:row.dataset.linked==='1'}))
      const badges=new Map()
      function paint(){
        const ordered=[...ranges].sort((a,b)=>a[0]-b[0])
        let next=0, end=0, hasHidden=false
        const visible=[]
        for(const row of rows){
          const line=Number(row.dataset.sourceLine)
          while(next<ordered.length&&ordered[next][0]<line)end=Math.max(end,ordered[next++][1])
          const hidden=line<=end
          row.classList.toggle('sv-fold-hidden',hidden)
          hasHidden||=hidden
          if(!hidden)visible.push(row)
        }
        pane.classList.toggle('sv-has-folded',hasHidden)
        setFoldedSourceRows(pane,hasHidden?visible:null)
        for(const button of toggles){
          const start=Number(button.dataset.foldLine), closed=ranges.has(start)
          button.textContent=closed?'▸':'▾';button.setAttribute('aria-expanded',String(!closed))
          button.title=closed?'設計単位を展開':'設計単位を折り畳む'
          const badge=badges.get(start)
          if(badge){
            const counts=foldedMappedCounts(mappedLines,start,ranges.get(start)??start)
            badge.hidden=!closed||(!counts.count&&!counts.linked)
            badge.textContent='表示範囲内: 対応行 '+counts.count+' · 選択関連行 '+counts.linked
            badge.title='読み込み済みの行のみを集計'
          }
        }
        for(const skip of skips)skip.hidden=!ranges.has(Number(skip.dataset.foldLine))
        pane.dispatchEvent(new Event('sv-fold-changed',{bubbles:true}))
      }
      const used=new Set()
      for(const item of [...items,...detailItems]){
        if(used.has(item.line))continue
        used.add(item.line)
        const row=byLine.get(item.line)
        if(!row)continue
        const button=document.createElement('button')
        button.type='button';button.className='sv-fold-control sv-fold-toggle';button.dataset.foldLine=item.line
        toggles.push(button)
        button.setAttribute('aria-label',item.name+' の折り畳み')
        button.onclick=event=>{
          event.stopPropagation()
          if(ranges.has(item.line))ranges.delete(item.line);else ranges.set(item.line,item.endLine)
          paint()
        }
        row.prepend(button)
        const badge=document.createElement('span')
        badge.className='sv-fold-control sv-fold-badge'
        badge.hidden=true
        badges.set(item.line,badge)
        row.append(badge)
        if(items.includes(item)){
          const detail=document.createElement('button'), selected=details.get(key)?.line===item.line
          detail.type='button';detail.className='sv-fold-control sv-fold-detail'
          detail.textContent=selected?'内部折り畳みを解除':'内部を解析'
          detail.onclick=event=>{
            event.stopPropagation()
            const previous=details.get(key)
            if(previous)for(const start of ranges.keys())
              if(start>previous.line&&start<=previous.end)ranges.delete(start)
            if(selected)details.delete(key)
            else details.set(key,{line:item.line,end:item.endLine})
            refresh(view,null)
          }
          row.append(detail)
        }
        if(item.endLine>last&&item.endLine<view.file.lines){
          const skip=document.createElement('button')
          skip.type='button';skip.className='sv-fold-control sv-fold-skip';skip.textContent='単位の次へ'
          skip.dataset.foldLine=item.line
          skips.push(skip)
          skip.onclick=event=>{event.stopPropagation();jump(item.endLine+1)}
          row.append(skip)
        }
      }
      pane.classList.toggle('sv-has-fold-controls',toggles.length>0)
      paint()
    }
    const active=controller=new AbortController()
    async function readWindow(from,to,moduleLine=null){
      const pages=await readSourcePages(from,to,192,3,active.signal,async(start,end)=>{
        const query=new URLSearchParams({artifact:view.art,hash:view.hash,first:String(start),last:String(end)})
        if(moduleLine!==null)query.set('moduleLine',String(moduleLine))
        const response=await request('/api/v1/sv-fold-window?'+query,{signal:active.signal,headers:{'X-SAEL-Session':session()||''}})
        if(!response.ok)throw Error('Fold boundaries unavailable')
        return response.json()
      })
      return pages.flatMap(page=>page.items)
    }
    ;(async()=>{
      const items=pages.get(pageKey)??await readWindow(first,last)
      if(active.signal.aborted)return
      if(!pages.has(pageKey)){
        pages.set(pageKey,items)
        while(pages.size>32)pages.delete(pages.keys().next().value)
      }
      apply(items)
      const selected=details.get(key)
      if(!selected||selected.end<first||selected.line>last)return
      const detailKey=pageKey+'/module/'+selected.line
      try{
        const nested=pages.get(detailKey)??await readWindow(first,last,selected.line)
        if(active.signal.aborted)return
        pages.set(detailKey,nested)
        while(pages.size>32)pages.delete(pages.keys().next().value)
        apply(items,nested)
      }catch{
        if(!active.signal.aborted){
          const row=pane.querySelector('[data-source-line="'+selected.line+'"] .sv-fold-detail')
          if(row){
            row.textContent='内部解析不可・再試行'
            row.onclick=event=>{event.stopPropagation();refresh(view,null)}
          }
        }
      }
    })().catch(()=>{
      if(active.signal.aborted||ticket!==generation||getView()!==view)return
      message.textContent='RTLの設計単位を取得できませんでした。原文は引き続き表示できます。'
      status.hidden=false
    })
  }
  return {refresh}
}
