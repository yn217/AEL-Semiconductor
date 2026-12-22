// Runs only on the opt-in read-only probe server.
const checks=[]
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms))
async function waitFor(test,label,timeout=20000){
  const until=performance.now()+timeout
  while(performance.now()<until){
    if(test())return
    await pause(50)
  }
  throw Error('Timeout: '+label)
}
function check(value,label){
  checks.push({check:label,passed:!!value})
  if(!value)throw Error(label)
}
const find=selector=>document.querySelector(selector)
async function click(selector){
  await waitFor(()=>find(selector),selector)
  find(selector).click()
}
try{
  await waitFor(()=>find('#jump option'),'initial workbench')
  {
    const {sourceRangePoint,textSlice,invalidateSourceRange}=await import('/rendering/trace-edges.mjs')
    const row=document.createElement('div')
    row.dataset.sourceLine='1'
    row.style.cssText='position:fixed;top:0;left:0;white-space:pre;opacity:0;pointer-events:none'
    const node=document.createTextNode('😀a'.repeat(300))
    row.append(node);document.body.append(row)
    try{
      const bounds={left:0,right:100000,top:0,bottom:innerHeight}
      const span={startLine:1,endLine:1,startColumn:257,endColumn:260}
      function matches(){
        const slice=textSlice(node.data,0,256,259),range=document.createRange()
        range.setStart(node,slice.from);range.setEnd(node,slice.to)
        const expected=range.getBoundingClientRect().right
        return Math.abs(sourceRangePoint(row,span,bounds,'right').x-expected)<0.1
      }
      check(matches(),'Long Unicode trace endpoint matches DOM range')
      node.data='日😀'.repeat(300)
      check(matches(),'Changed Unicode node refreshes trace columns')
      const replacement=document.createElement('span')
      replacement.textContent=node.data
      row.replaceChildren(replacement)
      invalidateSourceRange(row)
      const range=document.createRange(),slice=textSlice(replacement.firstChild.data,0,256,259)
      range.setStart(replacement.firstChild,slice.from);range.setEnd(replacement.firstChild,slice.to)
      check(Math.abs(sourceRangePoint(row,span,bounds,'right').x-range.getBoundingClientRect().right)<0.1,
        'Replaced syntax nodes refresh cached trace columns')
    }finally{row.remove()}
    const viewport=document.createElement('div'), longRow=document.createElement('div')
    viewport.style.cssText='position:fixed;top:0;left:0;width:100px;height:40px;overflow:auto;opacity:0'
    longRow.style.cssText='white-space:pre;font:14px monospace;width:max-content'
    longRow.dataset.sourceLine='1';longRow.textContent='x'.repeat(200)
    viewport.append(longRow);document.body.append(viewport)
    try{
      const early={startLine:1,endLine:1,startColumn:1,endColumn:4}
      const late={startLine:1,endLine:1,startColumn:190,endColumn:194}
      const bounds=()=>viewport.getBoundingClientRect()
      check(!!sourceRangePoint(longRow,early,bounds(),'right')&&
        !sourceRangePoint(longRow,late,bounds(),'right'),'Horizontal trace visibility before scroll')
      viewport.scrollLeft=viewport.scrollWidth-viewport.clientWidth
      check(!sourceRangePoint(longRow,early,bounds(),'right')&&
        !!sourceRangePoint(longRow,late,bounds(),'right'),'Horizontal trace visibility after scroll')
    }finally{viewport.remove()}
  }
  const layoutFrame=document.createElement('iframe')
  layoutFrame.title='Wide comparison layout probe'
  layoutFrame.style.cssText='position:fixed;left:0;top:0;width:2560px;height:1440px;opacity:0;pointer-events:none;border:0'
  layoutFrame.src='/?layoutChild=1';document.body.append(layoutFrame)
  try{
    let ready=false
    for(let attempt=0;attempt<3&&!ready;attempt++){
      try{
        await waitFor(()=>layoutFrame.contentDocument?.readyState==='complete'&&layoutFrame.contentDocument.querySelector('#jump option')&&
          layoutFrame.contentDocument.querySelector('#three-pane')?.disabled===false,'wide workspace',6000)
        ready=true
      }catch(error){
        if(attempt===2)throw error
        layoutFrame.src='/?layoutChild=1&attempt='+(attempt+1)
      }
    }
    const doc=layoutFrame.contentDocument, preset=doc.querySelector('#three-pane')
    preset.click()
    await waitFor(()=>!doc.querySelector('#compare-patterns').hidden&&
      doc.querySelector('#compare-patterns').parentElement.dataset.compareInline==='true'&&
      doc.querySelector('#compare-patterns').getBoundingClientRect().width>100,'three pane layout')
    const rects=['#spec','#rtl','#compare-patterns'].map(s=>doc.querySelector(s).getBoundingClientRect())
    check(rects.every(r=>r.width>300&&r.height>100)&&rects[0].right<=rects[1].left&&
      rects[1].right<=rects[2].left,'Wide preset displays three independent panes '+rects.map(r=>[r.left,r.right,r.width,r.height].map(Math.round).join(',')).join(' / '))
    const share=rects[0].width/rects.reduce((n,r)=>n+r.width,0)
    check(Math.abs(share-.4)<.03,'Wide preset uses 40 percent specification width')
    doc.querySelector('#compare-pattern-toggle').click()
    check(preset.getAttribute('aria-pressed')==='false'&&doc.querySelector('#compare-patterns').hidden,
      'Wide preset restores two pane mode')
    const splitter=doc.querySelector('#workspace > input'), ratio=splitter.value
    splitter.dispatchEvent(new layoutFrame.contentWindow.KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true}))
    check(splitter.value!==ratio,'Comparison splitter supports keyboard resize')
    splitter.value=ratio
    splitter.dispatchEvent(new layoutFrame.contentWindow.Event('input',{bubbles:true}))
    const jump=doc.querySelector('#jump')
    jump.value='REQ-FIFO-002'
    jump.dispatchEvent(new layoutFrame.contentWindow.Event('change',{bubbles:true}))
    const rightMode=doc.querySelector('#right-kind')
    rightMode.value='rtl'
    rightMode.dispatchEvent(new layoutFrame.contentWindow.Event('change',{bubbles:true}))
    await waitFor(()=>doc.querySelector('#spec .selected'),'selected specification in wide workspace')
    await waitFor(()=>doc.querySelector('#rtl .selected')||
      !doc.querySelector('#candidate-preview')?.hidden,'RTL selection or candidate')
    const candidate=doc.querySelector('#candidate-preview')
    if(candidate&&!candidate.hidden)candidate.click()
    const panes=['#spec','#rtl'].map(s=>doc.querySelector(s))
    const {findVisibleSelection,isVisible}=await import('/state/keep-selection.mjs')
    await waitFor(()=>panes.every(p=>{
      const row=findVisibleSelection(p)
      return row&&isVisible(p.getBoundingClientRect(),row.getBoundingClientRect())
    }),'selected rows visible before resize '+panes.map(p=>p.querySelectorAll('.selected').length).join('/'),10000)
    await new Promise(resolve=>layoutFrame.contentWindow.requestAnimationFrame(()=>
      layoutFrame.contentWindow.requestAnimationFrame(resolve)))
    const selected=panes.map(p=>({...findVisibleSelection(p).dataset}))
    layoutFrame.style.height='500px'
    await pause(900)
    const currentPositions=()=>panes.map((p,i)=>{
      const row=p.querySelector('[data-source-line="'+selected[i].sourceLine+'"]')
      const bounds=p.getBoundingClientRect(), item=row?.getBoundingClientRect()
      return {ok:row?.dataset.sourceArtifact===selected[i].sourceArtifact&&isVisible(bounds,item),
        line:selected[i].sourceLine, pane:[bounds.top,bounds.bottom], row:item?[item.top,item.bottom]:null}
    })
    await waitFor(()=>currentPositions().every(p=>p.ok),'selected rows visible after resize',6000)
    const positions=currentPositions()
    check(positions.every(p=>p.ok),'Selected comparison rows remain visible after viewport resize '+JSON.stringify(positions))
  }finally{layoutFrame.remove()}
  const {renderSourceMetadataFailure}=await import('/features/spec-rtl/source-window.mjs')
  const failurePane=document.createElement('div')
  let retries=0
  renderSourceMetadataFailure(failurePane,['<script>source</script>','次の行'],42,()=>retries++)
  check(failurePane.querySelector('pre').textContent.includes('000042  <script>source</script>')&&
    !failurePane.querySelector('script,mark'),'Failed link metadata retains safe unhighlighted source')
  failurePane.querySelector('button').click()
  check(retries===1&&!!failurePane.querySelector('[role=status]'),'Failed link metadata offers retry')
  const {markdownLine}=await import('/rendering/markdown-line.js')
  const listTemplate=document.createElement('template')
  listTemplate.innerHTML=markdownLine('  - **信号😀** と *条件*',[[6,9]]).html
  check(!!listTemplate.content.querySelector('.md-list-marker')&&
    !!listTemplate.content.querySelector('strong mark')&&!!listTemplate.content.querySelector('em'),
    'Markdown list and emphasis retain source mapping')
  const {interactionFindingView}=await import('/features/operation-combination/interaction-preview.mjs')
  let inspected=null
  const findingView=interactionFindingView([{code:'conflicting_literals',expectationIds:['A','B']}],
    [{id:'A'},{id:'B'}],item=>{inspected=item.id})
  findingView.querySelectorAll('button')[1].click()
  check(inspected==='B'&&findingView.textContent.includes('競合'),'Interaction diagnostics open their evidence')
  const {prepareSvAnalysis}=await import('/rendering/sv-lex-jobs.mjs')
  const {svWindowAnalysis,renderSvSlice}=await import('/rendering/sv-lex.mjs')
  const dense=Array.from({length:32},()=>('assign logic x = 1; ').repeat(100))
  const transferred=await prepareSvAnalysis(dense,{})
  check(ArrayBuffer.isView(transferred.tokens[0]),'RTL worker transfers packed tokens')
  const reference=svWindowAnalysis(dense)
  check(renderSvSlice(dense[0],transferred.tokens[0],100,130,s=>s)===
    renderSvSlice(dense[0],reference.tokens[0],100,130,s=>s),'Packed RTL tokens render identically')
  if(new URLSearchParams(location.search).has('traceRemoteProbe')){
    // The narrow layout intentionally shows one pane at a time.
    const frame=document.createElement('iframe')
    frame.style.cssText='position:fixed;left:0;top:0;width:1600px;height:900px;z-index:9999;pointer-events:none;border:0'
    frame.src='/?layoutChild=1';document.body.append(frame)
    await waitFor(()=>frame.contentDocument?.querySelector('#jump option'),'wide trace workspace')
    const win=frame.contentWindow,doc=frame.contentDocument,nativeFetch=win.fetch.bind(win)
    const findIn=selector=>doc.querySelector(selector)
    let injected=false,continued=false,edgeCalls=0,edgeEvents=[]
    win.addEventListener('sael:trace-edges',e=>edgeEvents.push([e.detail.rtl,!!e.detail.resolve,e.detail.edges?.length]))
    win.fetch=async(input,options)=>{
      const url=new URL(String(input),location.href)
      if(url.pathname.includes('/impact-edges/'))edgeCalls++
      const response=await nativeFetch(input,options)
      if(!url.pathname.includes('/impact-edges/')||!response.ok)return response
      if(url.searchParams.get('excludeSource')?.includes('ANC-PROBE-HIDDEN'))continued=true
      if(injected)return response
      const data=await response.json()
      injected=true
      data.overflow=true
      data.groups=[{sources:[{id:'ANC-PROBE-HIDDEN',artifact:'ART-SPEC',valid:true,
        snapshot:{span:{startLine:1,endLine:1,startColumn:100000,endColumn:100001}}}],destinations:[]}]
      return new Response(JSON.stringify(data),{status:200,headers:{'Content-Type':'application/json'}})
    }
    try{
      const jump=findIn('#jump')
      jump.value='REQ-FIFO-003-A';jump.dispatchEvent(new win.Event('change'))
      await waitFor(()=>findIn('#status').textContent.includes('REQ-FIFO-003-A')&&
        !findIn('#candidate-preview').hidden,'remote candidate action')
      findIn('#candidate-preview').click()
      try{await waitFor(()=>continued,'remote clipped endpoint continuation')}
      catch(error){throw Error(error.message+' · requests '+edgeCalls+' · injected '+injected+
        ' · events '+JSON.stringify(edgeEvents.slice(-3))+' · panes '+['spec','rtl'].map(id=>{
          const p=findIn('#'+id),r=p.getBoundingClientRect()
          return [r.width,r.height,p.querySelectorAll('[data-source-line]').length,p.querySelector('[data-source-line]')?.dataset.sourceArtifact].join('/')
        }).join(','))}
      check(injected&&continued,'Indexed trace lookup continues past a clipped endpoint')
    }finally{win.fetch=nativeFetch;frame.remove()}
  }else if(new URLSearchParams(location.search).has('sourceDiffNavigationProbe')){
    await click('#diff-open')
    await waitFor(()=>find('#source-diff-dialog')?.open,'source diff dialog')
    const dialog=find('#source-diff-dialog'),part=key=>dialog.querySelector('[data-'+key+']')
    await waitFor(()=>[...part('file').options].some(o=>o.value==='ART-RTL'),'RTL diff file')
    part('file').value='ART-RTL'
    part('form').requestSubmit()
    await waitFor(()=>part('status').textContent.includes('範囲比較'),'initial source comparison')
    check(!part('next-change').disabled&&part('prev-change').disabled,'Distant source change available')
    for(const mismatch of ['snapshot','artifact','commit']){
      const nativeFetch=window.fetch
      try{
        window.fetch=async(input,options)=>{
          const response=await nativeFetch(input,options)
          if(!String(input).includes('/api/v1/source-diff?')||!response.ok)return response
          const result=await response.json()
          if(mismatch==='snapshot')result.snapshotId='other'
          if(mismatch==='artifact')result.data.artifactId='OTHER'
          if(mismatch==='commit')result.data.commit='0'.repeat(40)
          return new Response(JSON.stringify(result),{status:200,headers:{'Content-Type':'application/json'}})
        }
        part('next-change').click()
        await waitFor(()=>part('status').textContent.includes('比較の版または表示位置が一致しません'),
          mismatch+' mismatch rejected')
        check(!part('rows').querySelector('.diff-cell'),'Mismatched '+mismatch+' cannot render source')
      }finally{window.fetch=nativeFetch}
      part('form').requestSubmit()
      await waitFor(()=>part('status').textContent.includes('範囲比較'),'comparison recovered')
    }
    part('next-change').click()
    await waitFor(()=>part('rows').textContent.includes('// first changed line'),'first change jump')
    check(!part('next-change').disabled,'Second source change available')
    part('next-change').click()
    await waitFor(()=>part('rows').textContent.includes('// second changed line')&&
      part('next-change').disabled,'second change jump')
    const longRows=[...part('rows').querySelectorAll('button')].filter(b=>b.textContent==='長行の続きを表示')
    check(longRows.length===2,'Both versions offer long-line inspection')
    const columns=find('#source-diff-columns-dialog'),columnPart=key=>columns.querySelector('[data-'+key+']')
    for(const [kind,character] of [['removed','界'],['added','新']]){
      const button=longRows.find(b=>b.closest('.diff-cell')?.classList.contains(kind))
      check(!!button,'Long-line '+kind+' version available')
      button.click()
      await waitFor(()=>columns.open&&columnPart('text').textContent.includes(character),'long source window')
      columnPart('next').click()
      await waitFor(()=>columnPart('status').textContent.includes('列 4097'),'next Unicode columns')
      const expected=Array.from('// '+(character+'😀').repeat(5000)).slice(4096,8192).join('')
      check(columnPart('text').textContent===expected,'Long-line Unicode columns preserved')
      columnPart('prev').click()
      await waitFor(()=>columnPart('status').textContent.includes('列 1 から'),'previous Unicode columns')
      columnPart('column').value='9001'
      columnPart('jump').requestSubmit()
      await waitFor(()=>columnPart('status').textContent.includes('列 9001 から'),'direct Unicode column jump')
      check(columnPart('text').textContent===Array.from('// '+(character+'😀').repeat(5000)).slice(9000).join(''),
        'Direct column jump preserves Unicode')
      if(kind==='removed'){
        const displayed=columnPart('text').textContent
        columnPart('column').value='999999'
        columnPart('jump').requestSubmit()
        await waitFor(()=>columnPart('status').textContent.includes('表示中の列 9001'),'invalid column rejected')
        check(columnPart('text').textContent===displayed&&!columnPart('retry').hidden,
          'Invalid column preserves the displayed source and offers retry')
        const nativeFetch=window.fetch
        try{
          window.fetch=async(input,options)=>{
            const response=await nativeFetch(input,options)
            if(!String(input).includes('/api/v1/source-diff-columns')||!response.ok)return response
            const data=await response.json();data.snapshotId='different-snapshot'
            return new Response(JSON.stringify(data),{status:200,headers:{'Content-Type':'application/json'}})
          }
          columnPart('column').value='8001';columnPart('jump').requestSubmit()
          await waitFor(()=>columnPart('status').textContent.includes('版または表示位置が一致しません'),
            'mismatched column snapshot rejected')
          check(columnPart('text').textContent===displayed,'Mismatched snapshot cannot replace displayed source')
        }finally{window.fetch=nativeFetch}
        columnPart('retry').click()
        await waitFor(()=>columnPart('status').textContent.includes('列 8001 から'),'column retry succeeds')
        columnPart('prev').click()
        await waitFor(()=>columnPart('status').textContent.includes('列 9001 から'),'retry preserves history')
      }
      columnPart('prev').click()
      await waitFor(()=>columnPart('status').textContent.includes('列 1 から'),'column jump history')
      columnPart('close').click()
    }
    part('prev-change').click()
    await waitFor(()=>part('rows').textContent.includes('// first changed line'),'previous change jump')
    check(part('prev-change').disabled&&!part('next-change').disabled,'Change navigation returns to first change')
    part('close').click()
  }else if(new URLSearchParams(location.search).has('selectionBurstProbe')){
    const select=find('#jump'),ids=[...select.options].map(o=>o.value).filter(id=>id.startsWith('REQ-PROBE-'))
    check(ids.length>=2,'Burst fixture requirements available')
    const originalFetch=window.fetch,pending=[]
    let returned=0
    window.fetch=async(input,options)=>{
      if(!String(input).includes('/window/REQ-PROBE-'))return originalFetch(input,options)
      let release
      const gate=new Promise(resolve=>{release=resolve})
      pending.push({url:String(input),release})
      // Deliberately ignore cancellation to simulate a late transport.
      const response=await originalFetch(input,{...options,signal:undefined})
      await gate
      returned++
      return response
    }
    try{
      for(let i=0;i<100;i++){
        select.value=ids[i%ids.length];select.dispatchEvent(new Event('change'))
        await new Promise(requestAnimationFrame)
      }
      await waitFor(()=>pending.length>=2,'delayed window responses')
      // Cached selections may not issue requests. Finish on a known delayed
      // request so the final response can be released before older ones.
      const final=pending.at(-1).url.match(/\/window\/(REQ-PROBE-\d+)\?/)[1]
      // Obtain the expected selection from an independent, unmodified session.
      const reference=document.createElement('iframe')
      reference.title='Selection reference'
      reference.style.cssText='position:fixed;left:0;top:0;width:1280px;height:720px;opacity:0;pointer-events:none;border:0'
      reference.src='/?layoutChild=1'
      document.body.append(reference)
      const rows=doc=>[...doc.querySelectorAll('#spec .raw.selected')]
        .map(row=>[row.dataset.sourceLine||'',row.textContent.trim()])
      let expected
      try{
        await waitFor(()=>reference.contentDocument?.querySelector('#jump option[value="'+final+'"]'),
          'reference selection available')
        const doc=reference.contentDocument,control=doc.querySelector('#jump')
        control.value=final
        control.dispatchEvent(new Event('change'))
        await waitFor(()=>doc.querySelector('#status')?.textContent.startsWith(final+'　')&&rows(doc).length>0,
          'reference selection rendered')
        expected=JSON.stringify(rows(doc))
      }finally{reference.remove()}
      select.value=final;select.dispatchEvent(new Event('change'))
      await new Promise(requestAnimationFrame)
      const latest=pending.findLast(item=>item.url.includes('/window/'+final+'?'))
      check(!!latest,'100 selections include delayed responses · '+pending.length+' requests')
      latest.release()
      await waitFor(()=>find('#status')?.textContent.includes(final)&&!find('#status').textContent.includes('取得中'),
        'latest selection rendered')
      check(JSON.stringify(rows(document))===expected,'Latest selection matches independent reference')
      let preserved=0
      for(const request of [...pending].reverse())if(request!==latest){
        request.release()
        await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))
        if(JSON.stringify(rows(document))!==expected)throw Error('Older response changed reference rows')
        preserved++
      }
      await waitFor(()=>returned===pending.length,'all delayed responses returned')
      check(preserved>0,'Older responses preserve reference rows · '+preserved)
      check(find('#status').textContent.includes(final)&&select.value===final,
        'Reverse responses preserve final selection')
      check(!!find('#spec .raw.selected'),'Final specification highlight remains visible')
    }finally{
      for(const request of pending)request.release()
      window.fetch=originalFetch
    }
  }else if(new URLSearchParams(location.search).has('sourceJumpRaceProbe')){
    await waitFor(()=>find('#status')?.textContent.includes('REQ-FIFO-003-A'),'initial workbench')
    const originalFetch=window.fetch
    let release, started=false
    const gate=new Promise(resolve=>{release=resolve})
    window.fetch=async(input,options)=>{
      if(String(input).includes('/window/REQ-PROBE-039?')){
        started=true
        const response=await originalFetch(input,{...options,signal:undefined})
        await gate
        return response
      }
      return originalFetch(input,options)
    }
    const jump=(id,line)=>window.dispatchEvent(new CustomEvent('sael:source-jump',{detail:{
      artifact:'ART-RTL',search:true,relatedIds:[id],
      span:{startLine:line,startColumn:1,endLine:line,endColumn:3}
    }}))
    try{
      jump('REQ-PROBE-039',1)
      await waitFor(()=>started,'delayed requirement window')
      jump('REQ-FIFO-003-A',2)
      await waitFor(()=>find('#rtl [data-source-line="2"] mark'),'latest source jump')
      release()
      await pause(500)
      check(find('#status').textContent.includes('REQ-FIFO-003-A'),'Late source jump cannot replace current requirement')
      check(!!find('#rtl [data-source-line="2"] mark'),'Latest source range remains highlighted')
    }finally{release();window.fetch=originalFetch}
  }else if(new URLSearchParams(location.search).has('definitionProbe')){
    await waitFor(()=>find('#status')?.textContent.includes('REQ-FIFO-003-A'),'initial workbench')
    const opener=document.createElement('button')
    opener.dataset.artifactOpen='ART-PROBE-TOP';document.body.append(opener);opener.click()
    try{await waitFor(()=>find('#rtl [data-source-artifact="ART-PROBE-TOP"][data-source-line="2"]'),'top RTL')}
    catch(error){throw Error(error.message+' · '+find('#artifact-tabs')?.textContent+' · '+find('#rtl')?.textContent.slice(0,80))}
    if(getComputedStyle(find('#pane-switch')).display!=='none')find('#pane-switch [data-pane="right"]').click()
    const row=find('#rtl [data-source-artifact="ART-PROBE-TOP"][data-source-line="2"]')
    row.scrollIntoView({block:'center',inline:'center'})
    const walker=document.createTreeWalker(row,NodeFilter.SHOW_TEXT)
    let node
    while((node=walker.nextNode())&&!node.data.includes('probe_leaf')){}
    check(!!node,'Module reference source visible')
    const range=document.createRange(), index=node.data.indexOf('probe_leaf')
    range.setStart(node,index+2);range.setEnd(node,index+3)
    const box=range.getBoundingClientRect()
    const caret=document.caretRangeFromPoint?.(box.left+1,(box.top+box.bottom)/2)
    if(!caret||!row.contains(caret.startContainer))throw Error('Caret outside RTL '+
      [box.left,box.top,innerWidth,innerHeight,document.elementFromPoint(box.left+1,(box.top+box.bottom)/2)?.tagName].join(','))
    row.dispatchEvent(new MouseEvent('click',{bubbles:true,ctrlKey:true,clientX:box.left+1,clientY:(box.top+box.bottom)/2}))
    try{await waitFor(()=>find('#rtl [data-source-artifact="ART-PROBE-LEAF"] mark'),'cross-file module definition')}
    catch(error){throw Error(error.message+' · '+find('#notice')?.textContent+' · '+find('#artifact-tabs')?.textContent)}
    check(!!find('#rtl [data-source-artifact="ART-PROBE-LEAF"] mark'),'Cross-file module definition highlighted')
    opener.click()
    await waitFor(()=>find('#rtl [data-source-artifact="ART-PROBE-TOP"][data-source-line="2"]'),'reopened top')
    const pane=find('#rtl')
    pane.focus()
    pane.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',altKey:true,bubbles:true,cancelable:true}))
    const picker=find('dialog[aria-label="RTL 定義へ移動"]')
    check(!!picker?.open,'Keyboard opens definition picker')
    const [lines,symbols]=picker.querySelectorAll('select')
    lines.value='2';lines.dispatchEvent(new Event('change'))
    const symbol=[...symbols.options].find(option=>option.textContent.startsWith('probe_leaf '))
    check(!!symbol,'Keyboard picker lists source identifier')
    symbols.value=symbol.value
    picker.querySelector('form').requestSubmit()
    await waitFor(()=>find('#rtl [data-source-artifact="ART-PROBE-LEAF"] mark'),'keyboard definition')
    check(true,'Keyboard definition opens the linked file')
    opener.remove()
  }else if(new URLSearchParams(location.search).has('reviewDockProbe')){
    await waitFor(()=>find('#status')?.textContent.includes('REQ-FIFO-003-A'),'initial workbench')
    {
      const row=[...document.querySelectorAll('#rtl .row')].find(r=>r.textContent.includes('assign'))
      check(!!row,'Keyboard review has an RTL source row')
      const walker=document.createTreeWalker(row,NodeFilter.SHOW_TEXT)
      let text
      while((text=walker.nextNode())&&!text.data.includes('assign')){}
      check(!!text,'Keyboard review has source text')
      const range=document.createRange(), start=text.data.indexOf('assign')
      range.setStart(text,start);range.setEnd(text,start+6)
      const selection=window.getSelection();selection.removeAllRanges();selection.addRange(range)
      document.dispatchEvent(new KeyboardEvent('keydown',{key:'Tab',bubbles:true}))
      selection.removeAllRanges() // Some browsers collapse the selection on focus transfer.
      find('#review-open').click() // Keyboard activation has no pointerdown.
      await waitFor(()=>!!find('#review-spans')?.value,'keyboard review capture')
      check(find('#review-source-context').textContent.includes('RTL原文'),
        'Keyboard activation retains the selected RTL range after focus transfer')
    }
    await waitFor(()=>find('#review-dialog')?.open,'review drawer')
    const drawer=find('#review-dialog'), workspace=find('#workspace'), handle=find('#review-resize')
    check(workspace.getBoundingClientRect().bottom<=drawer.getBoundingClientRect().top+1,
      'Review drawer preserves comparison area')
    const height=Number(handle.getAttribute('aria-valuenow'))
    handle.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowUp',bubbles:true,cancelable:true}))
    check(Number(handle.getAttribute('aria-valuenow'))>height,'Review drawer keyboard resize')
    check(workspace.getBoundingClientRect().height>0,'Comparison remains visible while reviewing')
    const row=[...document.querySelectorAll('#rtl .row')].find(r=>r.textContent.includes('assign'))
    check(!!row,'RTL source row is available')
    const walker=document.createTreeWalker(row,NodeFilter.SHOW_TEXT)
    let source
    while((source=walker.nextNode())&&!source.data.includes('assign')){}
    check(!!source,'RTL source text is available')
    const range=document.createRange(), start=source.data.indexOf('assign')
    range.setStart(source,start);range.setEnd(source,start+6)
    const selection=window.getSelection();selection.removeAllRanges();selection.addRange(range)
    find('#review-capture').click()
    await waitFor(()=>!!find('#review-spans').value,'captured RTL destination loaded')
    await pause(250)
    check(!find('#review-fields').hidden&&!!find('#review-spans').value&&
      find('#review-source-context').textContent.includes('RTL原文'),'Review captures selected RTL range')
    check(find('#review-to').value&&find('#review-spans').value.includes('-'),
      'Selected RTL range survives asynchronous destination loading')
    check(!find('#review-confirm').checked,'Captured range requires confirmation')
    await waitFor(()=>!find('#review-ranges').hidden,'anchor controls')
    const anchorSearch=find('#review-anchor-search')
    anchorSearch.value='NO-SUCH-ANCHOR-PROBE';anchorSearch.dispatchEvent(new Event('input'))
    await waitFor(()=>find('#review-anchor-more').hidden&&!find('#review-anchors').options.length,
      'anchor search completes')
    check(find('#review-anchors').options.length===0,'Anchor search filters existing ranges')
    anchorSearch.value='';anchorSearch.dispatchEvent(new Event('input'))
    await waitFor(()=>find('#review-anchors').options.length>0,'anchor results restored')
    check(true,'Anchor search restores available ranges')
    const anchorList=find('#review-anchors'), anchorId=anchorList.options[0].value
    find('#review-spans').value=''
    find('#review-spans').dispatchEvent(new Event('change'))
    anchorList.options[0].selected=true
    anchorList.dispatchEvent(new Event('change'))
    find('#review-preview-button').click()
    await waitFor(()=>find('#review-preview')?.textContent.includes(anchorId),'existing anchor preview')
    check(find('#review-preview').textContent.includes('追加予定'),
      'Existing anchor appears in the draft preview')
    check(!find('#review-confirm').checked,'Preview does not approve the draft')
    const jump=[...document.querySelectorAll('#review-preview button')]
      .filter(button=>button.textContent==='比較ビューで全範囲を表示').at(-1)
    check(!!jump,'Review preview offers full source navigation')
    jump.click()
    await waitFor(()=>find('#rtl mark'),'review source navigation')
    check(drawer.open,'Review remains open during source navigation')
    selection.removeAllRanges()
    find('#review-close').click()
    check(!drawer.open,'Review drawer closes')
  }else if(new URLSearchParams(location.search).has('evidenceLogProbe')){
    await waitFor(()=>find('#status')?.textContent.includes('REQ-FIFO-003-A'),'initial requirement')
    const mode=find('#right-kind');mode.value='evidence';mode.dispatchEvent(new Event('change'))
    await waitFor(()=>find('#verification select[aria-label="検証パタン"]'),'evidence picker')
    const picker=find('#verification select[aria-label="検証パタン"]')
    check([...picker.options].some(o=>o.value==='VP-FIFO-003-01'),'Synthetic test pattern is available')
    picker.value='VP-FIFO-003-01';picker.dispatchEvent(new Event('change'))
    await waitFor(()=>find('#verification [data-evidence-key="VP-FIFO-003-01/CP-01"]')||
      find('#verification button')?.textContent.includes('証跡原文'),'synthetic evidence')
    const open=[...document.querySelectorAll('#verification button')].find(b=>b.textContent.includes('証跡原文'))
    check(!!open,'Evidence offers registered log source')
    open.click()
    await waitFor(()=>find('#verification [data-source-artifact="ART-PROBE-LOG"][data-source-line="2"] mark'),
      'evidence log highlight',90000)
    check(find('#verification [data-source-line="2"]').textContent.includes('synthetic failure'),
      'Evidence opens and highlights the recorded log span')
    await waitFor(()=>[...document.querySelectorAll('#artifact-tabs button')].some(b=>
      b.textContent.includes('probe-result.log')&&!b.textContent.includes('保存中')),'log tab saved')
    check(!find('#artifact-tabs').textContent.includes('旧版保存を再試行'),'Log tab archive succeeds')
    for(const label of ['左ペインのファイルを開く','比較ファイルを開く']){
      const bar=label.startsWith('左')?find('#spec-tabs'):find('#artifact-tabs')
      ;[...bar.querySelectorAll('button')].find(b=>b.textContent.includes('ファイル')).click()
      const dialog=find('dialog[aria-label="'+label+'"]'),input=dialog.querySelector('input')
      input.value='probe-result.log';input.dispatchEvent(new Event('input',{bubbles:true}))
      await waitFor(()=>[...dialog.querySelectorAll('[data-results] button')].some(b=>b.textContent.includes('probe-result.log')),
        'log search '+label)
      check(dialog.open,'Log is searchable in '+label)
      if(label.startsWith('左')){
        dialog.querySelector('[data-results] button').click()
        await waitFor(()=>find('#spec [data-source-artifact="ART-PROBE-LOG"][data-source-line="2"]'),'left log source')
        check(find('#spec [data-source-line="2"]').textContent.includes('synthetic failure'),'Log opens in left comparison pane')
      }else dialog.querySelector('[data-close]').click()
    }
  }else if(new URLSearchParams(location.search).has('evidenceProbe')){
    await waitFor(()=>find('#status')?.textContent.includes('REQ-FIFO-003-A'),'initial requirement')
    const mode=find('#right-kind');mode.value='evidence';mode.dispatchEvent(new Event('change'))
    await waitFor(()=>find('#verification select[aria-label="検証パタン"]'),'evidence pattern picker')
    const patterns=find('#verification select[aria-label="検証パタン"]')
    check(patterns.options.length>0,'Evidence lists linked patterns')
    const cp=find('#verification select[aria-label="チェックポイント"]')
    check(!!cp&&cp.options.length>0,'Evidence lists checkpoints')
    if(cp.options.length>1){cp.selectedIndex=1;cp.dispatchEvent(new Event('change'))}
    const key=patterns.value+'/'+cp.value
    await waitFor(()=>find('#verification .compare-evidence')?.dataset.evidenceKey===key,'checkpoint evidence result',90000)
    check(find('#verification .compare-evidence').textContent.includes('実行証跡'),'Evidence API result shown')
    const snapshot=await (await fetch('/api/snapshot')).json()
    const result=await (await fetch('/api/browse/'+snapshot.snapshotId+'/checkpoint-evidence/'+patterns.value+
      '?'+new URLSearchParams({checkpoint:cp.value,start:'0',size:'20'}))).json()
    const labels={pass:'PASS',fail:'FAIL',not_run:'未実行',inconclusive:'判定不能',blocked:'保留',
      stale:'旧版',demo:'DEMO',multiple:'複数実行'}
    check(find('#verification .compare-evidence strong').textContent.endsWith(labels[result.state]||result.state),
      'Displayed evidence state matches selected checkpoint API')
    check(mode.value==='evidence'&&!find('#verification').hidden,'Evidence remains in comparison pane')
    find('#left-pattern').click()
    check(mode.value==='evidence','Pattern view preserves evidence comparison mode')
    await waitFor(()=>find('#spec .cp-select'),'left pattern checkpoint')
    const left= find('#spec .cp-select'), patternId=left.closest('.pattern-card').dataset.id
    left.click()
    await waitFor(()=>find('#verification .compare-evidence')?.dataset.evidenceKey===patternId+'/'+left.dataset.checkpoint,
      'left checkpoint evidence',90000)
    check(true,'Left pattern checkpoint opens matching evidence')
  }else if(new URLSearchParams(location.search).has('coverageProbe')){
    await click('header button[data-antecedent-open],header button[data-coverage-open]')
    const dialog=find('dialog[aria-label="SVA 前件カバレッジ"]')
    await waitFor(()=>dialog?.open&&dialog.querySelectorAll('article').length===14,'coverage counters')
    check(dialog.textContent.includes('a_full_reject · 6 hits'),'Recorded counter displayed')
    const zero=dialog.querySelector('[data-zero]');zero.click()
    check(dialog.querySelectorAll('article').length===0,'Zero filter respects measured hits')
    check(dialog.textContent.includes('証明結果や機能カバレッジ率を示しません'),'Coverage scope is explicit')
    zero.click()
    const sva=dialog.querySelector('[data-sva]')
    const option=[...sva.options].find(o=>o.textContent.endsWith('fifo_sva.sv'))
    check(!!option,'SVA source can be explicitly selected')
    sva.value=option.value;sva.dispatchEvent(new Event('change'))
    const row=[...dialog.querySelectorAll('article')].find(a=>a.textContent.includes('a_full_reject'))
    row.querySelector('button').click()
    await waitFor(()=>row.querySelector('div')?.querySelector('button'),'same-name SVA candidate',90000)
    check(true,'Recorded counter finds exact assertion label')
    row.querySelector('div').querySelector('button').click()
    await waitFor(()=>find('#verification [data-source-artifact][data-linked="1"]'),'SVA source jump',15000)
    check(!dialog.open,'SVA source opens after explicit candidate selection')
    check(!!find('#verification [data-linked="1"] mark'),'Source jump highlights the selected assertion')
  }else if(new URLSearchParams(location.search).has('tabPositionProbe')){
    const {visibleSourcePosition}=await import('/features/spec-rtl/source-window.mjs')
    await waitFor(()=>find('#rtl [data-source-line]'),'RTL source')
    const pane=find('#rtl')
    pane.scrollTop=120
    await pause(150)
    const position=visibleSourcePosition(pane)
    check(!!position&&position.line>0,'Visible source position is recorded')
    const row=pane.querySelector('[data-source-line="'+position.line+'"]')
    const header=pane.firstElementChild?.classList.contains('paging')?pane.firstElementChild.getBoundingClientRect().height:0
    check(row.getBoundingClientRect().bottom>pane.getBoundingClientRect().top+header,'Position skips obscured rows')
    const display=pane.style.display
    pane.style.display='none'
    check(visibleSourcePosition(pane)===null,'Hidden pane preserves saved position')
    pane.style.display=display
  }else if(new URLSearchParams(location.search).has('guideProbe')){
    await waitFor(()=>find('#spec .raw')||find('#spec article'),'guide specification')
    await click('[data-pick]')
    check(document.activeElement===find('#jump'),'Guide focuses requirement picker')
    if(find('#source').textContent!=='原文')await click('#source')
    let operations=0
    await click('#spec [data-id=REQ-FIFO-002]');operations++
    await waitFor(()=>find('[data-context]').textContent.includes('REQ-FIFO-002'),'guide context')
    check(true,'Guide identifies selected requirement')
    const next=find('[data-next]')
    await waitFor(()=>next.textContent==='RTL候補を表示','guide candidate action')
    next.click();operations++
    await waitFor(()=>find('#rtl mark'),'guide RTL highlight')
    await waitFor(()=>document.querySelectorAll('#rtl mark').length>=2,'multiple candidate ranges')
    check(true,'Multiple candidate ranges highlighted')
    const first=find('.candidate-state').textContent
    check(!find('.candidate-state').hidden,'Guide labels unapproved candidate')
    await click('[data-related-step="1"]');operations++
    await waitFor(()=>find('.candidate-state').textContent!==first,'guide next RTL range')
    check(true,'Guide navigates another RTL range')
    await waitFor(()=>next.textContent.includes('検証パタン'),'guide RTL selected')
    next.click();operations++
    await waitFor(()=>find('#verification .cp-select'),'guide pattern checkpoints')
    check(find('#right-kind').value==='pattern','Guide opens verification patterns')
    await waitFor(()=>find('.link-overlay > path')?.style.display==='none','unverified connector hidden')
    check(true,'Unverified pattern selections do not draw trace connectors')
    check(operations===4,'Requirement to RTL ranges and pattern in four actions')
    find('#verification .cp-select').click()
    const frame=document.createElement('iframe')
    frame.style.cssText='position:fixed;left:0;top:0;width:1440px;height:900px;opacity:0;pointer-events:none;border:0'
    frame.src='/?layoutChild=1'
    document.body.append(frame)
    try{
      await waitFor(()=>frame.contentDocument?.querySelector('#spec mark'),'wide specification',90000)
      const child=frame.contentDocument, mode=child.querySelector('#right-kind')
      mode.value='pattern';mode.dispatchEvent(new frame.contentWindow.Event('change'))
      await waitFor(()=>child.querySelector('#verification .cp-select'),'wide pattern',90000)
      child.querySelector('#verification .cp-select').click()
      await waitFor(()=>child.querySelector('#link-lines')?.title.includes('要求と検証パタンの登録参照'),
        'registered pattern reference connector',20000)
      check(true,'Selected pattern draws its registered requirement reference')
    }finally{frame.remove()}
    await waitFor(()=>next.textContent.includes('実行証跡'),'guide checkpoint')
    next.click()
    await waitFor(()=>find('#right-kind').value==='evidence','guide evidence')
    check(true,'Guide opens checkpoint evidence')
    await waitFor(()=>Object.keys(localStorage).some(k=>k.startsWith('sael.last-work:')&&
      localStorage.getItem(k).includes('REQ-FIFO-002')),'guide resume persistence')
    check(Object.keys(localStorage).some(k=>k.startsWith('sael.last-work:')&&localStorage.getItem(k).includes('REQ-FIFO-002')),
      'Guide saves identifier-only resume state')
  }else{
  await waitFor(()=>find('#spec .raw')||find('#spec article'),'specification')
  await click('#source')
  await click('#spec [data-id=REQ-FIFO-003-A]')
  await waitFor(()=>!find('#candidate-preview').hidden,'candidate action')
  check(!find('#rtl mark'),'Candidate requires explicit action')
  await click('#candidate-preview')
  await waitFor(()=>find('#rtl mark'),'RTL highlight')
  check(find('#rtl mark')?.textContent.includes('wr_accept'),'RTL candidate source')
  check(!find('.candidate-state')?.hidden,'Candidate labelled unapproved')
  // Exercise the actual panes, including the narrow-screen comparison mode.
  const mobileSplit=find('#mobile-split'), workspace=find('#workspace')
  const narrow=getComputedStyle(find('#pane-switch')).display!=='none'
  if(find('#source').textContent==='原文')find('#source').click()
  const initiallyStacked=workspace.classList.contains('stacked')
  const orientation=find(narrow?'#mobile-orientation':'#split-orientation')
  const openedSplit=narrow&&mobileSplit.getAttribute('aria-pressed')!=='true'
  if(openedSplit)mobileSplit.click()
  if(initiallyStacked)orientation.click()
  try{
    const specPane=find('#spec'), rtlPane=find('#rtl')
    const left=specPane.getBoundingClientRect(), right=rtlPane.getBoundingClientRect()
    check(left.width>0&&right.width>0&&left.right<=right.left+1,'Both comparison panes visible')
    check(getComputedStyle(specPane).overflowY==='auto'&&getComputedStyle(rtlPane).overflowY==='auto','Independent scroll containers')
    const leftTop=specPane.scrollTop, rightTop=rtlPane.scrollTop
    const leftMax=specPane.scrollHeight-specPane.clientHeight
    if(leftMax>1){
      specPane.scrollTop=leftTop>0?0:Math.min(40,leftMax)
      check(rtlPane.scrollTop===rightTop,'Specification scrolling preserves RTL position')
      specPane.scrollTop=leftTop
    }
    check(workspace.getBoundingClientRect().width>0,'Workspace remains visible')
    await waitFor(()=>{
      const path=find('.link-overlay > path')
      return find('#link-lines')?.title.includes('要求とRTLのTrace単位の関連')&&
        path?.style.display!=='none'&&path?.getAttribute('d')?.startsWith('M')
    },'Registered trace geometry')
    check(!!find('.link-overlay > path')?.getAttribute('d'),'Registered trace endpoints')
    orientation.click()
    await waitFor(()=>workspace.classList.contains('stacked'),'split orientation')
    const a=find('#workspace > section:first-child').getBoundingClientRect()
    const b=find('#workspace > section:nth-of-type(2)').getBoundingClientRect()
    check(a.bottom<=b.top+1&&a.height>0&&b.height>0,'Stacked comparison geometry')
    check(!narrow||orientation.textContent==='左右分割','Mobile orientation label')
    orientation.click()
  }finally{
    if(workspace.classList.contains('stacked')!==initiallyStacked)orientation.click()
    if(openedSplit)mobileSplit.click()
  }
  const dockToggle=find('[data-trace-toggle]')
  if(dockToggle.getAttribute('aria-expanded')!=='true'){
    dockToggle.click()
    await waitFor(()=>find('[data-trace-page]').textContent.includes('/'),'Trace dock page')
    const filter=find('[data-trace-filter]')
    filter.value='proposed';filter.dispatchEvent(new Event('change',{bubbles:true}))
    await waitFor(()=>find('#trace-dock tbody tr')?.lastElementChild.textContent==='候補','Proposed trace page')
    check(Array.from(document.querySelectorAll('#trace-dock tbody tr')).every(
      row=>row.lastElementChild.textContent==='候補'),'Global trace state filter')
    filter.value='all';filter.dispatchEvent(new Event('change',{bubbles:true}))
    dockToggle.click()
  }
  await click('#diff-open')
  await waitFor(()=>find('#source-diff-dialog')?.open,'Version comparison')
  const diffSearch=find('#source-diff-dialog [data-search]')
  diffSearch.value='ART-RTL';diffSearch.dispatchEvent(new Event('input'))
  await waitFor(()=>!find('#source-diff-dialog [data-file]').disabled&&
    find('#source-diff-dialog [data-file]').value==='ART-RTL','Version file search')
  check(find('#source-diff-dialog [data-file]').value==='ART-RTL','Version comparison searches RTL files')
  find('#source-diff-dialog [data-impact]').click()
  if(new URLSearchParams(location.search).get('impactProbe')==='1'){
    await waitFor(()=>find('#source-diff-dialog [data-status]')?.textContent.includes('影響候補は'),
      'Impact snapshot report')
    check(!!find('#source-diff-dialog [data-rows] .diff-cell'),'Impact report rows')
    check(find('#source-diff-dialog [data-rows]').textContent.includes('再確認候補'),
      'Impact report identifies checkpoint review candidates')
    const drill=find('#source-diff-dialog [data-rows] details button')
    if(drill){
      const checkpoint=drill.textContent.split(' ')[0]
      drill.click()
      await waitFor(()=>find('#verification .selected-cp')?.textContent.includes(checkpoint),'impact checkpoint comparison')
      check(!find('#source-diff-dialog').open,'Impact checkpoint opens comparison')
    }
  }else{
    await waitFor(()=>find('#source-diff-dialog [data-status]')?.textContent.includes('直前 snapshot がありません'),
      'Impact without baseline')
    check(true,'Missing impact baseline explained')
  }
  if(find('#source-diff-dialog').open)find('#source-diff-dialog [data-close]').click()
  // The isolated impact fixture deliberately changes SVA source hashes.
  // The normal probe covers SVA navigation against the unchanged fixture.
  if(new URLSearchParams(location.search).get('impactProbe')!=='1'){
  const follow=find('#follow')
  check(follow.getAttribute('aria-pressed')==='true','Follow initially enabled')
  follow.click()
  check(follow.getAttribute('aria-pressed')==='false','Follow disabled')
  follow.click()
  check(follow.getAttribute('aria-pressed')==='true','Follow enabled')
  const theme=find('#theme'), light=document.body.classList.contains('light')
  theme.click()
  check(document.body.classList.contains('light')!==light,'Theme switched')
  theme.click()
  check(document.body.classList.contains('light')===light,'Theme restored')
  const pin=find('#pin')
  pin.click()
  check(!!find('#fixed')?.textContent,'RTL pinned')
  pin.click()
  check(!find('#fixed')?.textContent,'RTL unpinned')
  await click('#compare-pattern-toggle')
  await waitFor(()=>!find('#compare-patterns').hidden,'pattern comparison')
  check(!find('#compare-patterns').hidden,'Pattern comparison opened')
  const cp=find('#compare-patterns .compare-check button')
  check(!!cp,'Comparison checkpoint available')
  cp.click()
  await waitFor(()=>find('#compare-patterns .compare-sva-code .row.selected'),'comparison SVA')
  check(!!find('#compare-patterns .compare-sva-code .row.selected'),'Comparison SVA selected')
  await waitFor(()=>find('#compare-patterns .compare-evidence strong')?.textContent.startsWith('実行証跡 · '),
    'checkpoint evidence response')
  check(!!find('#compare-patterns .compare-evidence strong'),'Checkpoint evidence state rendered')
  for(const row of document.querySelectorAll('#compare-patterns .compare-evidence p')){
    check(/コマンド記録一致|コマンド記録無効|コマンド未照合/.test(row.textContent),
      'Checkpoint command verification shown independently')
  }
  await click('#compare-pattern-toggle')
  const kind=find('#right-kind')
  kind.value='pattern'
  kind.dispatchEvent(new Event('change',{bubbles:true}))
  await waitFor(()=>find('#verification article'),'verification patterns')
  check(!!find('#verification article'),'Pattern cards rendered')
  await click('#verification [data-id=VP-FIFO-003-03]')
  await click('#verification [data-checkpoint=CP-04]')
  check(!!find('#verification [data-checkpoint=CP-04][aria-pressed=true]'),'Checkpoint selected')
  await click('#verification [data-id^=ANC-SVA]')
  await waitFor(()=>find('#right-kind')?.value==='sva'&&find('#verification .row'),'SVA source')
  check(!!find('#verification .row'),'SVA source rendered')
  await click('#pattern-back')
  check(find('#right-kind').value==='pattern','Return to pattern')
  const rightKind=find('#right-kind')
  rightKind.value='rtl'
  rightKind.dispatchEvent(new Event('change',{bubbles:true}))
  await waitFor(()=>!find('#sv-outline-open').hidden,'RTL outline action')
  await click('#sv-outline-open')
  const outline='dialog[aria-label="RTL 設計単位"]'
  await waitFor(()=>find(outline+' [data-units] button'),'RTL outline units')
  check(find(outline)?.open,'RTL outline opened')
  check(find(outline+' [data-units] button').textContent.includes('sync_fifo'),'RTL outline source module')
  find(outline+' [data-units] button').click()
  check(!find(outline).open,'RTL outline navigated')
  await click('#sv-fold-enable')
  await waitFor(()=>find('#rtl .sv-fold-toggle'),'RTL fold boundaries')
  const fold=find('#rtl .sv-fold-toggle')
  const foldSelection=find('#status').textContent
  fold.click()
  check(fold.getAttribute('aria-expanded')==='false'&&!!find('#rtl .sv-fold-hidden'),'RTL unit collapsed')
  check(find('#status').textContent===foldSelection,'RTL folding preserves selection')
  fold.click()
  check(fold.getAttribute('aria-expanded')==='true'&&!find('#rtl .sv-fold-hidden'),'RTL unit expanded')
  await click('#rtl .sv-fold-detail')
  await waitFor(()=>find('#rtl .sv-fold-toggle[data-fold-line="33"]'),'RTL statement fold')
  const statementFold=find('#rtl .sv-fold-toggle[data-fold-line="33"]')
  statementFold.click()
  check(statementFold.getAttribute('aria-expanded')==='false'&&!!find('#rtl .sv-fold-hidden'),'RTL always block collapsed')
  statementFold.click()
  check(statementFold.getAttribute('aria-expanded')==='true','RTL always block expanded')
  await click('#sv-fold-enable')
  await click('#decision-preview-open')
  const decision='dialog.decision-preview'
  await waitFor(()=>find(decision+' tbody tr'),'decision rows')
  check(find(decision).open&&find(decision+' tbody').children.length===20,'Decision preview first page')
  const gaps=find(decision+' [data-gaps-only]')
  gaps.checked=true;gaps.dispatchEvent(new Event('change',{bubbles:true}))
  await waitFor(()=>find(decision+' [role=status]')?.textContent.includes('走査'),'Decision gap scan')
  check([...find(decision+' tbody').rows].every(row=>
    [...row.cells].some(cell=>/未定義|未判定|競合|要レビュー/.test(cell.textContent))),
    'Decision gap rows only')
  {
    const originalFetch=window.fetch,create=URL.createObjectURL,savePicker=window.showSaveFilePicker
    let csvBlob,requested=false
    const prevent=event=>{if(event.target.matches('a[download]'))event.preventDefault()}
    window.fetch=(input,options)=>{
      if(String(input).includes('/decision-preview?')&&String(input).includes('gaps=1'))requested=true
      return originalFetch(input,options)
    }
    URL.createObjectURL=blob=>{csvBlob=blob;return create.call(URL,blob)}
    // Exercise the bounded download fallback even on browsers with a native
    // save picker, which requires an interactive file dialog.
    window.showSaveFilePicker=undefined
    document.addEventListener('click',prevent,true)
    try{
      find(decision+' [data-export-csv]').click()
      await waitFor(()=>csvBlob,'Decision gap CSV')
      const csv=await csvBlob.text()
      check(requested,'Decision CSV requests server gap filter')
      check(csv.trimEnd().split('\r\n').slice(1).every(line=>line.endsWith(',true')),
        'Decision gap CSV contains only gaps')
    }finally{
      window.fetch=originalFetch;URL.createObjectURL=create;window.showSaveFilePicker=savePicker
      document.removeEventListener('click',prevent,true)
    }
  }
  gaps.checked=false;gaps.dispatchEvent(new Event('change',{bubbles:true}))
  await waitFor(()=>find(decision+' tbody').children.length===20,'Decision gap filter reset')
  const axis=find(decision+' [data-axis]'),value=find(decision+' [data-value]')
  axis.value='rst';axis.dispatchEvent(new Event('change',{bubbles:true}))
  value.value='1';find(decision+' [data-add]').click()
  await waitFor(()=>find(decision+' tbody').children.length===12,'Filtered decision rows')
  check(true,'Decision filter applies across pages')
  const cells=find(decision+' tbody').rows[0].cells
  cells[0].click();cells[1].dispatchEvent(new MouseEvent('click',{bubbles:true,ctrlKey:true}))
  check(document.querySelectorAll(decision+' td[aria-selected=true]').length===2,'Decision multi-cell selection')
  const handle=find(decision+' .decision-resize'),col=find(decision+' col')
  const width=col.style.width
  handle.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true}))
  check(col.style.width!==width,'Decision column resize')
  find(decision+' [data-clear]').click()
  await waitFor(()=>find(decision+' tbody').children.length===20,'Unfiltered decision rows')
  find(decision+' [data-next]').click()
  await waitFor(()=>find(decision+' tbody tr')&&find(decision+' tbody').children.length===4,'decision next page')
  check(find(decision+' [data-prev]').disabled===false,'Decision preview pagination')
  {
    const matrix=find(decision+' [data-matrix-toggle]')
    matrix.checked=true;matrix.dispatchEvent(new Event('change',{bubbles:true}))
    await waitFor(()=>find(decision+' [role=status]')?.textContent.includes('集計範囲 0–24 / 24'),
      'Decision matrix across pages')
    const counts=[...document.querySelectorAll(decision+' tbody button')]
      .reduce((sum,button)=>sum+Number.parseInt(button.textContent),0)
    check(counts===24,'Decision matrix aggregates all filtered pages')
    matrix.checked=false;matrix.dispatchEvent(new Event('change',{bubbles:true}))
    await waitFor(()=>find(decision+' tbody')?.rows.length===20,'Decision matrix closed')
    find(decision+' [data-next]').click()
    await waitFor(()=>find(decision+' tbody')?.rows.length===4,'Decision second page restored')
  }
  find(decision+' tbody button').click()
  const linked=Array.from(document.querySelectorAll(decision+' [data-detail] button'))
    .find(button=>button.textContent.includes(' · rtl · '))
  check(!!find(decision+' [data-detail] strong')&&!!linked,'Decision cell linked RTL candidate')
  linked.click()
  await waitFor(()=>!find(decision).open&&find('#rtl mark'),'decision source jump')
  await click('#interaction-preview-open')
  const interaction='dialog.interaction-preview'
  await waitFor(()=>find(interaction+' [data-matrix] button:not([disabled])'),'interaction matrix')
  const forward=find(interaction+' [data-left=READ][data-right=WRITE]')
  const reverse=find(interaction+' [data-left=WRITE][data-right=READ]')
  check(!!forward&&!forward.disabled&&forward.textContent===reverse?.textContent,'Symmetric interaction matrix')
  forward.click()
  await waitFor(()=>find(interaction+' [data-cases] button'),'interaction cases')
  const gapFilter=find(interaction+' [data-gaps]')
  gapFilter.click()
  await waitFor(()=>find(interaction+' [data-cases] h3')?.textContent.includes('READ / WRITE'),
    'filtered interaction pair restored')
  check(find(interaction+' [data-left=READ][data-right=WRITE]').getAttribute('aria-pressed')==='true',
    'Gap filter preserves selected operation pair')
  gapFilter.click()
  await waitFor(()=>find(interaction+' [data-cases] button'),'unfiltered interaction pair restored')
  find(interaction+' [data-cases] button').click()
  await waitFor(()=>find(interaction+' .timing-grid button'),'interaction timeline')
  check(!!find(interaction+' [data-timeline] table'),'Interaction timeline')
  const temporal=find(interaction+' [data-timeline] details')
  check(!!temporal?.querySelector('button'),'Interaction temporal endpoints available')
  temporal.open=true
  temporal.querySelector('button').click()
  check(document.activeElement?.matches('.timing-grid [data-step]'),'Temporal endpoint focuses its edge')
  check(!!find(interaction+' .timing-grid thead th[colspan="4"]')&&
    !!find(interaction+' .timing-grid tbody th'),'Horizontal timing phases')
  const wavePoint=find(interaction+' .timing-waves g[role=button]')
  check(!!wavePoint,'Binary expectation waveform available')
  wavePoint.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}))
  check(!!find(interaction+' [data-detail] button'),'Waveform sample opens evidence')
  const signalSearch=find(interaction+' [aria-label="時系列の信号を検索"]')
  signalSearch.value='wr_accept';signalSearch.dispatchEvent(new Event('input',{bubbles:true}))
  const filteredSignals=[...document.querySelectorAll(interaction+' .timing-grid tbody th')]
  check(filteredSignals.length>0&&filteredSignals.every(th=>th.textContent.includes('wr_accept')),'Timing signal filter')
  signalSearch.value='';signalSearch.dispatchEvent(new Event('input',{bubbles:true}))
  find(interaction+' .timing-grid button').click()
  check(!!find(interaction+' [data-detail] button'),'Interaction source evidence')
  if(new URLSearchParams(location.search).get('reviewProbe')==='1'){
    const edit=Array.from(document.querySelectorAll(interaction+' [data-detail] button'))
      .find(b=>b.textContent.includes('修正案を編集'))
    edit.click()
    await waitFor(()=>find(interaction+' [data-detail] form textarea'),'gap draft editor')
    const form=find(interaction+' [data-detail] form'), fields=form.querySelectorAll('textarea')
    fields[0].value+='（隔離試験）';fields[1].value='隔離した修正案保存の検証'
    form.querySelector('[type=submit]').click()
    await waitFor(()=>form.textContent.includes('を保存しました'),'gap draft saved',90000)
    check(form.textContent.includes('原文は未変更'),'Gap draft saved without source edit')
  }
  find(interaction+' [data-close]').click()
  if(new URLSearchParams(location.search).get('reviewProbe')==='1'){
    await click('#review-open')
    const target=await (async()=>{
      await waitFor(()=>find('#review-target option[value="TR-RTL-003-A"]'),'review target')
      return find('#review-target')
    })()
    target.value='TR-RTL-003-A'
    target.dispatchEvent(new Event('change',{bubbles:true}))
    await waitFor(()=>find('#review-preview')?.textContent.includes('wr_accept'),'review preview')
    const reason=find('#review-reason'), confirm=find('#review-confirm')
    reason.value='隔離fixtureでの版競合検証'
    reason.dispatchEvent(new Event('input',{bubbles:true}))
    confirm.checked=true
    confirm.dispatchEvent(new Event('change',{bubbles:true}))
    const originalFetch=window.fetch.bind(window), statuses=[]
    window.fetch=async(input,init)=>{
      if(input!=='/api/v1/reviews'||init?.method!=='POST')return originalFetch(input,init)
      // Two clients submit the same snapshot. Return the second, stale
      // response to the real review UI to exercise its conflict handling.
      const first=await originalFetch(input,init)
      statuses.push(first.status)
      if(!first.ok)return first
      const stale=await originalFetch(input,init)
      statuses.push(stale.status)
      return stale
    }
    try{
      await click('#review-approve')
      await waitFor(()=>find('#review-status')?.textContent.includes('409'),'review conflict')
      check(statuses[0]===200&&statuses[1]===409,'Stale review rejected')
      check(find('#review-approve').disabled,'Conflict prevents overwrite')
      check(find('#review-status').textContent.includes('版競合'),'Conflict shown in review UI')
    }finally{window.fetch=originalFetch}
  }
  await waitFor(()=>!find('#related-stepper').hidden,'related range controls')
  const rangeNext=find('[data-related-step="1"]')
  check(!rangeNext.disabled&&!!find('[data-related-step="-1"]'),'Related range buttons available')
  rangeNext.click()
  await waitFor(()=>find('#rtl mark')||find('#related-stepper small').textContent.includes('ありません'),
    'related range navigation')
  check(!!find('#rtl mark'),'Related range navigation highlights source')
  if(find('#source').textContent==='原文')find('#source').click()
  if(find('#source-format').textContent==='整形表示')find('#source-format').click()
  await waitFor(()=>find('#spec [data-cell-start]'),'Specification table cells')
  const cell=find('#spec [data-cell-start]')
  check(!!cell,'Specification table cell available')
  cell.click()
  check(cell.classList.contains('cell-selected'),'Specification cell selected')
  const specRanges=Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='仕様範囲の関連')
  specRanges.click()
  const cellDialog=find('dialog[aria-label="選択範囲の関連"]')
  await waitFor(()=>cellDialog?.open&&cellDialog.textContent.includes('範囲 ·'),'Specification cell lookup')
  check(cellDialog.textContent.includes('選択範囲の関連'),'Specification cell related anchors')
  cellDialog.querySelector('header button').click()
  window.dispatchEvent(new CustomEvent('sael:source-jump',{detail:{artifact:'ART-RTL',search:true,
    span:{startLine:1,startColumn:1,endLine:3,endColumn:2}}}))
  await waitFor(()=>find('#rtl [data-source-line="2"] mark'),'Multiline source jump')
  check(!!find('#rtl [data-source-line="1"] mark')&&!!find('#rtl [data-source-line="3"] mark'),
    'Multiline source jump highlights every intersecting line')
  const {markdownLine:renderLink,projectReference}=await import('/rendering/markdown-line.js')
  const catalog=(await (await fetch('/api/snapshot')).json()).records
  const spec=catalog.find(r=>r.kind==='Artifact'&&r.artifactKind==='spec')
  const rtl=catalog.find(r=>r.kind==='Artifact'&&r.artifactKind==='rtl')
  const target='../'.repeat(spec.path.split('/').length-1)+rtl.path
  const files=new Map([[rtl.path,rtl]])
  const holder=document.createElement('div')
  holder.innerHTML=renderLink('[RTL]('+target+')',[],false,null,false,
    path=>projectReference(spec.path,path,files)?.id).html
  document.body.append(holder)
  const link=holder.querySelector('[data-artifact-open]')
  check(!!link,'Registered specification link rendered')
  link.click()
  await waitFor(()=>find('#rtl [data-source-artifact="'+rtl.id+'"]'),'linked RTL source')
  check([...document.querySelectorAll('#artifact-tabs button')].some(b=>b.textContent.includes(rtl.path)),
    'Registered specification link opens RTL tab')
  if(new URLSearchParams(location.search).has('pinProbe')){
    await waitFor(()=>!find('#artifact-tabs').textContent.includes('保存中'),'isolated source pin')
    check(!find('#artifact-tabs').textContent.includes('旧版保存を再試行'),'Isolated source pin succeeds')
  }
  holder.remove()
  const inspectorToggle=find('#inspector-toggle')
  inspectorToggle.click()
  await waitFor(()=>{const panel=find('#context-inspector');return panel&&!panel.hidden&&panel.querySelector('h3')},
    'Inspector loaded')
  const inspector=find('#context-inspector')
  check(!inspector.hidden&&inspectorToggle.getAttribute('aria-expanded')==='true'&&
    !!inspector.querySelector('h3'),'Context inspector opens for current requirement')
  const inspectorLink=inspector.querySelector('article button')
  if(inspectorLink){
    inspectorLink.click()
    check(!!inspector.querySelector('[aria-current=true]'),'Inspector tracks selected related range')
  }
  inspector.querySelector('header button').click()
  check(inspector.hidden&&document.activeElement===inspectorToggle,'Inspector closes and restores focus')
  const related=find('#links button[data-id]')
  if(related){
    check(/^\d+\/\d+ · (承認済|候補) · (直接|子要求経由) · .+ L\d+ · .+/.test(related.textContent),
      'Related range shows position, ownership, file and role')
    const selected=find('#jump').value
    const targetLine=related.textContent.match(/L(\d+)/)?.[1]
    related.dispatchEvent(new FocusEvent('focusin',{bubbles:true}))
    check(find('#jump').value===selected,'Related link prefetch leaves selection unchanged')
    related.click()
    await waitFor(()=>targetLine&&find('#rtl [data-source-line="'+targetLine+'"] mark'),'focused related link')
    check(!!find('#rtl [data-source-line="'+targetLine+'"] mark'),'Focused related link opens highlighted RTL')
  }
  const context=await (await fetch('/api/snapshot')).json()
  window.dispatchEvent(new CustomEvent('sael:ai-review',{detail:{snapshotId:context.snapshotId,
    profileId:context.profileId,requirementId:find('#jump').value,targetId:'TEST-TRACE',inputDigest:'test',
    modelId:'probe',verdict:'insufficient',summary:'Browser probe candidate',limitations:[],
    findings:[{sourceKind:'rtl',artifactId:rtl.id,span:{startLine:1,startColumn:1,endLine:1,endColumn:2},
      severity:'low',category:'probe',issue:'test',quote:'test',impact:'test'}]}}))
  await waitFor(()=>{const panel=find('#ai-review-dock');return panel&&!panel.hidden&&panel.textContent.includes('Browser probe candidate')},'AI review initialization')
  const ai=find('#ai-review-dock')
  check(!ai.hidden&&ai.textContent.includes('Browser probe candidate'),'AI review opens beside comparison')
  const draft=ai.querySelector('textarea');draft.value='question draft';draft.dispatchEvent(new Event('input'))
  const maximize=[...ai.querySelectorAll('header button')].find(b=>b.textContent==='最大化')
  maximize.click()
  check(ai.classList.contains('maximized')&&ai.querySelector('textarea').value==='question draft',
    'AI dock preserves draft when maximized')
  ;[...ai.querySelectorAll('header button')].find(b=>b.textContent==='元に戻す').click()
  check(ai.querySelector('textarea').value==='question draft','AI dock restores draft after layout change')
  const freeze=[...ai.querySelectorAll('header button')].find(b=>b.textContent==='選択に追従 ON')
  freeze.click()
  check(ai.textContent.includes('固定対象')&&ai.querySelector('textarea').value==='question draft',
    'AI dock pins its question scope')
  ai.querySelector('article button').click()
  await waitFor(()=>find('#rtl [data-source-line="1"] mark'),'AI finding source jump')
  check(!!find('#rtl [data-source-line="1"] mark'),'AI finding opens its cited source')
  ai.querySelector('header button:last-child').click()
  const requirementId=find('#jump').value
  const requirement=context.records.find(r=>r.id===requirementId)
  const hint=requirement?.sourcePreview||requirement?.sourceAnchors
    ?.map(id=>context.records.find(r=>r.id===id)).find(anchor=>anchor?.valid)
  check(!!hint,'Manual answer probe has a registered source anchor')
  if(hint){
    const file=context.records.find(r=>r.id===hint.artifact), span=hint.snapshot.span
    const lines=await (await fetch('/api/lines/'+file.id+'/'+file.hash+'/'+span.startLine)).json()
    const quote=lines.slice(0,span.endLine-span.startLine+1).map((line,i)=>{
      const chars=Array.from(line), start=i===0?span.startColumn-1:0
      return chars.slice(start,i===span.endLine-span.startLine?span.endColumn-1:undefined).join('')
    }).join('\n')
    find('#ai-dock-toggle').click()
    const resume=[...ai.querySelectorAll('header button')].find(b=>b.textContent==='対象を固定中')
    resume?.click()
    const question=ai.querySelector('textarea')
    question.value='Check the condition';question.dispatchEvent(new Event('input'))
    ;[...ai.querySelectorAll('button')].find(b=>b.textContent==='質問の保存内容を確認').click()
    await waitFor(()=>ai.querySelector('pre')?.textContent.includes('citations'),'question source preview')
    check(ai.querySelector('pre').textContent.includes(hint.id),'Question preview includes registered source')
    const answer={snapshotId:context.snapshotId,profileId:context.profileId,requirementId,targetRefs:[],
      modelLabel:'probe',verdict:'insufficient',summary:'Manual probe answer',limitations:[],
      findings:[{anchorId:hint.id,quote,category:'probe',severity:'low',issue:'test',impact:'test'}]}
    const upload=ai.querySelector('input[type=file]'), transfer=new DataTransfer()
    transfer.items.add(new File([JSON.stringify(answer)],'answer.json',{type:'application/json'}))
    upload.files=transfer.files;upload.dispatchEvent(new Event('change'))
    ai.querySelector('.ai-import button').click()
    await waitFor(()=>[...ai.querySelectorAll('.ai-import button')].some(b=>b.textContent==='判断候補に追加'),'answer preview')
    ;[...ai.querySelectorAll('.ai-import button')].find(b=>b.textContent==='判断候補に追加').click()
    check(ai.textContent.includes('Manual probe answer'),'Validated manual answer added as candidate')
    ai.querySelector('header button:last-child').click()
  }

  }
  }
}catch(error){
  const context=[error.message,find('#notice')?.textContent,find('#status')?.textContent].filter(Boolean).join(' · ')
  checks.push({check:String(context).slice(0,160),passed:false})
}
let snapshotId=null
try{snapshotId=(await (await fetch('/api/snapshot')).json()).snapshotId}catch{}
const result={checks,passed:checks.every(c=>c.passed),viewport:[innerWidth,innerHeight],snapshotId}
try{
  await fetch('/__probe/result',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify(result)})
}catch(error){console.error('Probe reporting failed',error)}
const status=document.createElement('p')
status.textContent='内蔵ブラウザ検証 '+(result.passed?'PASS':'FAIL')+' · '+checks.length+' 項目'
document.querySelector('footer')?.append(status)
