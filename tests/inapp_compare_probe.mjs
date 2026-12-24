// Focused read-only acceptance for the primary specification comparison flow.
const checks=[]
const find=selector=>document.querySelector(selector)
const pause=()=>new Promise(resolve=>setTimeout(resolve,50))
async function waitFor(test,label){
  const deadline=performance.now()+20000
  while(performance.now()<deadline){
    if(test())return
    await pause()
  }
  if(label==='Visible candidate trace'){
    const rect=el=>{if(!el)return null;const r=el.getBoundingClientRect()
      return [r.left,r.top,r.right,r.bottom].map(Math.round)}
    const describe=id=>{const pane=find(id);return {rect:rect(pane),scroll:pane?.scrollTop,
      marks:[...document.querySelectorAll(id+' mark')].slice(0,4).map(el=>[el.textContent.slice(0,32),rect(el)])}}
    const svg=find('.link-overlay'),path=svg?.querySelector(':scope > path')
    throw Error('Timeout: '+label+' '+JSON.stringify({spec:describe('#spec'),rtl:describe('#rtl'),
      svgDisplay:svg?.style.display,pathDisplay:path?.style.display,path:path?.getAttribute('d')}))
  }
  throw Error('Timeout: '+label)
}
function check(value,label){
  checks.push({check:label,passed:!!value})
  if(!value)throw Error(label)
}
function change(selector,value){
  const node=find(selector)
  if(!node)throw Error('Missing '+selector)
  node.value=value;node.dispatchEvent(new Event('change',{bubbles:true}))
}
async function click(selector){
  await waitFor(()=>find(selector),selector)
  find(selector).click()
}
try{
  const {sourceSelectionPoint}=await import('/features/spec-rtl/pointer-source-range.mjs')
  const {markdownLine}=await import('/rendering/markdown-line.js')
  const sample=document.createElement('div')
  sample.className='raw md-rendered';sample.dataset.sourceLine='1'
  sample.innerHTML='<span class="num">1</span>'+markdownLine('**甲😀** 後').html
  document.body.append(sample)
  const strong=sample.querySelector('strong'), index=[...sample.childNodes].indexOf(strong)
  check(sourceSelectionPoint(sample,index,'start')?.column===3,'Element start maps past Markdown syntax')
  check(sourceSelectionPoint(sample,index+1,'end')?.column===5,'Element end preserves Unicode source columns')
  sample.remove()
  await waitFor(()=>find('#jump option[value="REQ-FIFO-003"]'),'catalog')
  await waitFor(()=>find('#spec [data-source-line]')&&find('#rtl [data-source-line]')&&
    find('#independent-rtl-notice:not([hidden])'),'initial independent RTL')
  check(find('#independent-rtl-notice').textContent.includes('独立表示'),'Independent RTL is labelled')
  check(!find('#rtl mark'),'Independent RTL has no linked highlight')
  const firstCell=find('#spec .md-table [data-cell-start]')
  const initialSpecScroll=find('#spec').scrollTop
  check(!!firstCell&&firstCell.tabIndex===0,'Table exposes a single entry point')
  const tableRow=firstCell.closest('[data-source-line]')
  check([...tableRow.querySelectorAll('[data-cell-start]')].filter(c=>c.tabIndex===0).length===1,
    'Table header has one Tab stop')
  firstCell.focus()
  firstCell.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true}))
  const secondCell=document.activeElement
  check(secondCell!==firstCell&&secondCell.closest('[data-source-line]')===tableRow,'Arrow right moves between cells')
  secondCell.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowDown',bubbles:true}))
  check(document.activeElement.closest('[data-source-line]')!==tableRow,'Arrow down moves to the next table row')
  const pickerOpen=[...document.querySelectorAll('#spec-tabs button')].find(b=>b.textContent==='＋ ファイル')
  pickerOpen.click()
  const picker=find('dialog[aria-label="左ペインのファイルを開く"]')
  const pickerInput=picker.querySelector('input')
  pickerInput.value='fifo_sva.sv'
  pickerInput.dispatchEvent(new Event('input',{bubbles:true}))
  await waitFor(()=>[...picker.querySelectorAll('[data-results] button')].some(b=>b.textContent.includes('fifo_sva.sv')),
    'picker preview result')
  const previewButton=[...picker.querySelectorAll('[data-results] button')].find(b=>b.textContent.includes('fifo_sva.sv'))
  previewButton.focus()
  await waitFor(()=>performance.getEntriesByType('resource').some(e=>e.name.includes('/api/lines/ART-SVA/')),
    'bounded source prefetch')
  check(!find('#spec [data-source-artifact="ART-SVA"]'),'Picker preview leaves the source pane unchanged')
  picker.querySelector('[data-close]').click()
  document.activeElement?.blur()
  find('#spec').scrollTop=initialSpecScroll
  await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))
  const specBounds=find('#spec').getBoundingClientRect(), rtlBounds=find('#rtl').getBoundingClientRect()
  check(specBounds.width>0&&specBounds.height>0&&rtlBounds.width>0&&rtlBounds.height>0&&
    (specBounds.right<=rtlBounds.left+1||specBounds.bottom<=rtlBounds.top+1),'Both source panes visible')
  await click('#independent-rtl-notice button')
  await waitFor(()=>find('#rtl mark')&&find('#independent-rtl-notice').hidden,'candidate preview')
  check(find('.candidate-state')?.textContent.includes('未承認'),'Candidate remains unapproved')
  // The earlier picker check restores the original independent scroll.
  // Bring the specification endpoint into view before testing a visible
  // connector; off-screen endpoints must never be drawn.
  const traceSpecPane=find('#spec'), specMark=find('#spec mark')
  check(!!specMark,'Specification endpoint is highlighted')
  const specBox=traceSpecPane.getBoundingClientRect(), markBox=specMark.getBoundingClientRect()
  traceSpecPane.scrollTop+=markBox.top-specBox.top-specBox.height/2

  await waitFor(()=>{
    const overlay=find('.link-overlay'), path=overlay?.querySelector(':scope > path')
    return overlay&&getComputedStyle(overlay).display!=='none'&&path?.style.display!=='none'&&path?.getAttribute('d')
  },'Visible candidate trace')
  check(true,'Candidate trace visible in comparison layout')
  await click('#candidate-preview')
  await waitFor(()=>!find('#independent-rtl-notice').hidden,'independent view restored')
  // Select the requirement from its rendered source, then follow its link.
  change('#jump','REQ-FIFO-001')
  await waitFor(()=>find('#jump')?.value==='REQ-FIFO-001'&&find('#spec mark'),'initial requirement')
  const findParagraph=()=>[...document.querySelectorAll('#spec .md-rendered[data-hit]')].find(
    row=>row.textContent.includes('pre[n]でfullの場合、wr_enが1でもwriteを受理しない'))
  let paragraph=findParagraph()
  check(!!paragraph,'Rendered specification paragraph is available')
  paragraph.scrollIntoView({block:'center'})
  await waitFor(()=>findParagraph()?.isConnected,'rendered paragraph after scrolling')
  await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))
  paragraph=findParagraph()
  const sourceSpan=[...paragraph.querySelectorAll('[data-source-start]')].find(span=>{
    const start=Number(span.dataset.sourceStart)
    return start<=50&&start+Array.from(span.textContent).length>50&&span.getBoundingClientRect().width>0
  })
  const walker=sourceSpan&&document.createTreeWalker(sourceSpan,NodeFilter.SHOW_TEXT)
  const textNode=walker?.nextNode()
  check(textNode?.nodeType===3,'Rendered source text has a coordinate map')
  const offset=Array.from(textNode.data).slice(0,50-Number(sourceSpan.dataset.sourceStart)).join('').length
  const character=document.createRange()
  character.setStart(textNode,offset);character.setEnd(textNode,offset+1)
  const pane=find('#spec'), paneBounds=pane.getBoundingClientRect()
  const middle=(Math.max(0,paneBounds.top)+Math.min(innerHeight,paneBounds.bottom))/2
  pane.scrollTop+=character.getBoundingClientRect().top-middle
  let bounds=character.getBoundingClientRect()
  let x=bounds.left+bounds.width*.25,y=bounds.top+bounds.height*.5
  const caret=document.caretRangeFromPoint(x,y)
  check(!!caret&&sourceSpan.contains(caret.startContainer),'Pointer resolves to source')
  window.getSelection().collapse(textNode,offset)
  const sourceLine=sourceSpan.closest('[data-source-line]').dataset.sourceLine
  await waitFor(()=>find('#spec')?.parentElement.querySelector('.source-caret-status')?.textContent===`原文 L${sourceLine}:51`,
    'source caret position')
  check(true,'Rendered source caret shows original line and column')
  window.getSelection().removeAllRanges()
  // Selection can scroll the source into view. Recenter before measuring.
  pane.scrollTop+=character.getBoundingClientRect().top-middle
  bounds=character.getBoundingClientRect()
  x=bounds.left+bounds.width*.25;y=bounds.top+bounds.height*.5
  check(sourceSpan.contains(document.elementFromPoint(x,y)),'Source click remains in viewport')
  check(window.getSelection().isCollapsed,'Pointer selection is collapsed')
  sourceSpan.dispatchEvent(new MouseEvent('click',{bubbles:true,detail:1,
    clientX:x,clientY:y}))
  await waitFor(()=>find('#status [data-id="REQ-FIFO-003-B"]'),'specific specification owners')
  check(!find('#status [data-id="REQ-FIFO-003-A"]')&&!find('#status [data-id="REQ-FIFO-003-C"]'),
    'Rendered prose click excludes adjacent source anchors')
  find('#status [data-id="REQ-FIFO-003-B"]').click()
  await waitFor(()=>find('#jump')?.value==='REQ-FIFO-003-B','specific requirement')
  change('#jump','REQ-FIFO-001')
  await waitFor(()=>find('#jump')?.value==='REQ-FIFO-001'&&find('#spec mark'),'restore initial requirement')
  if(find('#source-format').hidden)find('#source').click()
  await waitFor(()=>!find('#source-format').hidden,'source format control')
  if(find('#source-format').textContent.includes('Markdown'))find('#source-format').click()
  await waitFor(()=>find('#spec .raw:not(.md-rendered)[data-source-line="39"]'),'raw specification')
  let rawRow=find('#spec .raw:not(.md-rendered)[data-source-line="39"]')
  rawRow.scrollIntoView({block:'center',behavior:'instant'})
  await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))
  rawRow=find('#spec .raw:not(.md-rendered)[data-source-line="39"]')
  const rawWalker=document.createTreeWalker(rawRow,NodeFilter.SHOW_TEXT)
  let rawNode,remaining=50
  while((rawNode=rawWalker.nextNode())){
    if(rawNode.parentElement.closest('.num'))continue
    const chars=Array.from(rawNode.data)
    if(remaining<chars.length)break
    remaining-=chars.length
  }
  check(!!rawNode,'Raw specification has source text')
  const rawOffset=Array.from(rawNode.data).slice(0,remaining).join('').length
  const rawChar=document.createRange()
  rawChar.setStart(rawNode,rawOffset);rawChar.setEnd(rawNode,rawOffset+1)
  const rawPane=find('#spec'), rawPaneBounds=rawPane.getBoundingClientRect()
  rawPane.scrollTop+=rawChar.getBoundingClientRect().top-
    (Math.max(0,rawPaneBounds.top)+Math.min(innerHeight,rawPaneBounds.bottom))/2
  const rawBounds=rawChar.getBoundingClientRect()
  rawNode.parentElement.dispatchEvent(new MouseEvent('click',{bubbles:true,detail:1,
    clientX:rawBounds.left+rawBounds.width*.25,clientY:rawBounds.top+rawBounds.height*.5}))
  await waitFor(()=>find('#status [data-id="REQ-FIFO-003-B"]'),'raw specific specification owners')
  check(!find('#status [data-id="REQ-FIFO-003-A"]')&&!find('#status [data-id="REQ-FIFO-003-C"]'),
    'Raw source click excludes adjacent anchors')
  find('#source-format').click()
  await waitFor(()=>find('#spec .md-rendered[data-source-line="39"]'),'formatted specification restored')
  const specRow=[...document.querySelectorAll('#spec [data-hit]')].find(
    row=>row.textContent.includes('pre[n]でfullの場合、wr_enが1でもwriteを受理しない'))
  check(!!specRow,'Specification requirement source is navigable')
  specRow.querySelector('.num').click()
  await waitFor(()=>find('#status [data-id="REQ-FIFO-003"]'),'source requirement owner')
  find('#status [data-id="REQ-FIFO-003"]').click()
  await waitFor(()=>find('#jump')?.value==='REQ-FIFO-003'&&find('#links [data-id="ANC-RTL-WR-ACCEPT"]'),'source selection')
  check(find('#jump').value==='REQ-FIFO-003','Specification source selects matching requirement')
  change('#jump','REQ-FIFO-003')
  await waitFor(()=>find('#spec .selected')&&find('#links [data-id="ANC-RTL-WR-ACCEPT"]'),'requirement')
  check(find('#jump').value==='REQ-FIFO-003','Requirement selected')
  change('#right-kind','rtl')
  await click('#links [data-id="ANC-RTL-WR-ACCEPT"]')
  await waitFor(()=>find('#rtl mark')?.textContent==='assign wr_accept = rst_n && wr_en && !full;','RTL span')
  check(find('#rtl mark').textContent==='assign wr_accept = rst_n && wr_en && !full;','Exact RTL source span')
  for(const [id,quote] of [
    ['ANC-RTL-WR-GUARD','end else if (wr_accept) begin'],
    ['ANC-RTL-WR-MEM','mem[wr_ptr] <= wr_data;'],
    ['ANC-RTL-WR-PTR','wr_ptr <= next_ptr(wr_ptr);']
  ]){
    await click('#links [data-id="'+id+'"]')
    await waitFor(()=>[...document.querySelectorAll('#rtl mark')].some(n=>n.textContent.includes(quote)),id)
    check(true,'Exact RTL span '+id)
  }
  check(find('#jump').value==='REQ-FIFO-003','Multiple RTL spans preserve requirement')
  check(find('#open-related-patterns').hidden,'Parent without direct patterns has no shortcut')
  change('#jump','REQ-FIFO-003-A')
  await waitFor(()=>find('#jump').value==='REQ-FIFO-003-A'&&!find('#open-related-patterns').hidden,'child verification shortcut')
  await click('#open-related-patterns')
  await waitFor(()=>find('#right-kind').value==='pattern'&&find('#verification .pattern-workspace'),'direct pattern workspace')
  check(find('#jump').value==='REQ-FIFO-003-A','Direct verification navigation preserves requirement')
  change('#right-kind','pattern')
  await click('#verification [data-id="VP-FIFO-003-03"]')
  await click('#verification .pattern-card.active [data-checkpoint="CP-04"]')
  await waitFor(()=>find('#verification [data-checkpoint="CP-04"][aria-pressed="true"]'),'checkpoint')
  check(find('#jump').value==='REQ-FIFO-003-A','Pattern preserves requirement')
  await click('#verification [data-observed-checkpoint="CP-04"] [data-id="ANC-SVA-A-FULL-SIMULTANEOUS"]')
  await waitFor(()=>find('#right-kind')?.value==='sva'&&
    [...document.querySelectorAll('#verification mark')].some(n=>n.textContent.includes('a_full_simultaneous')),'SVA span')
  check(find('#jump').value==='REQ-FIFO-003-A','SVA checkpoint preserves requirement')
  const specPane=find('#spec')
  specPane.scrollTop=Math.min(160,specPane.scrollHeight-specPane.clientHeight)
  const specScroll=specPane.scrollTop, selectedText=find('#spec mark')?.textContent
  change('#right-kind','rtl')
  await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))
  if(!(specScroll>0&&Math.abs(specPane.scrollTop-specScroll)<=1))checks.push({
    check:'Specification scroll diagnostics',passed:false,before:specScroll,after:specPane.scrollTop,
    scrollHeight:specPane.scrollHeight,clientHeight:specPane.clientHeight,
    split:find('#workspace')?.dataset.mobileSplit
  })
  check(specScroll>0&&Math.abs(specPane.scrollTop-specScroll)<=1,'RTL switch preserves specification scroll')
  check(!!selectedText&&find('#spec mark')?.textContent===selectedText,'RTL switch preserves specification selection')
  const follow=find('#follow'), rtlPane=find('#rtl')
  follow.click()
  check(follow.getAttribute('aria-pressed')==='false','Follow disabled')
  await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))
  specPane.scrollTop=80;rtlPane.scrollTop=120
  await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))
  const independentSpec=specPane.scrollTop, independentRtl=rtlPane.scrollTop
  check(independentSpec>0&&independentRtl>0,'Both panes independently scroll')
  specPane.scrollTop=independentSpec+20
  await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))
  check(rtlPane.scrollTop===independentRtl,'Specification scroll leaves RTL unchanged')
  // Exercise cancellation with real pane geometry and DOM input events.
  const {createPaneCenterQueue,cancelCenterOnUserInput}=await import('/features/spec-rtl/source-window.mjs')
  let flushCenter
  const testCenter=createPaneCenterQueue(callback=>{flushCenter=callback})
  const detachInput=cancelCenterOnUserInput(specPane,testCenter)
  try{
    const target=specPane.querySelector('.row,.raw')
    check(!!target,'Manual scroll cancellation has a source row')
    testCenter(specPane,target,false)
    specPane.dispatchEvent(new WheelEvent('wheel',{bubbles:true}))
    const beforeFlush=specPane.scrollTop
    flushCenter()
    check(specPane.scrollTop===beforeFlush,'Wheel cancels pending pane centering')
  }finally{detachInput()}
  const beforeResume=specPane.scrollTop
  follow.click()
  await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))
  check(follow.getAttribute('aria-pressed')==='true'&&specPane.scrollTop===beforeResume&&
    rtlPane.scrollTop===independentRtl,'Resuming follow preserves current scroll positions')
  await waitFor(()=>find('#rtl [data-hit][data-line="38"]'),'write pointer source')
  const pointer=find('#rtl [data-hit][data-line="38"]')
  pointer.querySelector('.num').click()
  await waitFor(()=>find('#status [data-id="REQ-FIFO-003-B"]'),'reverse pointer requirements')
  const owners=[...document.querySelectorAll('#status [data-id]')].map(b=>b.dataset.id)
  check(['REQ-FIFO-001','REQ-FIFO-003-B','REQ-FIFO-006'].every(id=>owners.includes(id)),
    'Write pointer lists all linked requirements')
  check(find('#jump').value==='REQ-FIFO-003-A','Multiple reverse matches do not choose automatically')
  find('#status [data-id="REQ-FIFO-003-B"]').click()
  await waitFor(()=>find('#jump').value==='REQ-FIFO-003-B'&&find('#spec mark'),'reverse specification jump')
  check(!!find('#spec mark'),'Reverse selection opens specification source')
}catch(error){
  checks.push({check:String(error.message),passed:false})
}
let snapshotId=null
try{snapshotId=(await (await fetch('/api/snapshot')).json()).snapshotId}catch{}
const result={scope:'AT-002/003/004/005/006 focused fixture flow',checks,passed:checks.every(c=>c.passed),
  viewport:[innerWidth,innerHeight],snapshotId}
const receipt=await fetch('/__probe/result',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(result)})
if(!receipt.ok)throw Error('Probe report rejected: '+receipt.status)
const status=document.createElement('p')
status.textContent='比較操作 '+(result.passed?'PASS':'FAIL')+' · '+checks.length
document.querySelector('footer')?.append(status)
