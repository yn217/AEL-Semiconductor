// Shared read-only code viewer UI for RTL/UVM/SVA (docs/69 6.1). Renders the pure models of rtl-viewer.mjs.
// Unknown values (scope, level, anchors, definitions) are shown as 未判定, never as confirmed values.
import {codeToolbarModel,sourceLocationBarModel,stepAnchor,traceGutterModel,symbolPopupModel,focusRange,lineSegments,decorateLines,utf16Index,indexDecorations,revealLine} from './rtl-viewer.mjs'
import {currentCoverageGutter,GUTTER_MARK,METRICS} from '../coverage/code-coverage.mjs'
import {prepareSvAnalysis} from '../../rendering/sv-lex-jobs.mjs'
import {tokenKinds} from '../../rendering/sv-lex.mjs'
import {overlappingAnchors,gutterCandidates,candidateWindow} from './code-click.mjs'
import {captureKeyedFocus} from '../../components/accessibility.mjs'
import {sourceJumpMatchesArtifact} from './source-window.mjs'
import {createFilePickerSearch} from './file-picker-search.mjs'
import {buildDecorationWindow,buildAnchorWindow} from './decoration-window.mjs'
const UNKNOWN='未判定'
const PAGE=192
const add=(doc,parent,tag,text,data={})=>{
  const el=doc.createElement(tag);el.textContent=text;Object.assign(el.dataset,data);parent.append(el);return el
}
const shown=v=>v==null?UNKNOWN:v

export function acceptViewerResponse(result,snapshot,artifact,profile){
  if(!result||typeof result!=='object'||result.state!=='ready'||!Array.isArray(result.lines)||!result.window||result.readOnly!==true)return {ok:false,reason:'invalid'}
  if(result.snapshotId!==snapshot||result.artifact!==artifact)return {ok:false,reason:'version-mismatch'}
  if(profile!==undefined&&result.profileId!==profile)return {ok:false,reason:'profile-mismatch'}
  return {ok:true}
}

// Source coordinates count Unicode code points, while DOM strings use UTF-16.
export function columnHighlightParts(text,start,span,line){
  const chars=Array.from(text)
  if(!span||line<span.startLine||line>span.endLine)return [text,'','']
  const from=Math.max(0,Math.min(chars.length,line===span.startLine?span.startColumn-start:0))
  const to=Math.max(from,Math.min(chars.length,line===span.endLine?span.endColumn-start:chars.length))
  if(from===to)return [text,'','']
  return [chars.slice(0,from).join(''),chars.slice(from,to).join(''),chars.slice(to).join('')]
}

export function viewerFiles(files){
  const kinds={rtl:'RTL',uvm:'UVM',test:'UVM',sva:'SVA'}
  return files.filter(f=>kinds[f.artifactKind]&&/\.(sv|svh|v|vh)$/i.test(f.path)).map(f=>({id:f.id,path:f.path,hash:f.hash,kind:kinds[f.artifactKind]}))
}

export function wordAt(text,column){
  if(typeof text!=='string'||!Number.isSafeInteger(column)||column<1)return null
  const re=/[A-Za-z_$][A-Za-z0-9_$]*/g
  for(let m;(m=re.exec(text));)if(column-1>=m.index&&column-1<m.index+m[0].length)return m[0]
  return null
}

export function renderToolbar(doc,host,model){
  host.replaceChildren()
  host.dataset.state=model.state
  for(const [key,label] of [['kind','種別'],['file','ファイル'],['version','版'],['profile','profile'],['scope','scope'],['level','解析level']]){
    const value=model[key]
    const el=add(doc,host,'span',`${label}: ${key==='version'&&value?value.slice(0,12):shown(value)}`,{field:key,known:String(value!=null)})
    if(key==='version'&&value)el.title=value
  }
  add(doc,host,'span',`状態: ${model.state==='unknown'?UNKNOWN:model.state}`,{field:'state'})
}

export function renderLocationBar(doc,host,model){
  host.replaceChildren()
  host.dataset.line=String(model.line);host.dataset.column=String(model.column)
  host.dataset.anchorIndex=String(model.anchorIndex);host.dataset.anchorCount=String(model.anchorCount)
  add(doc,host,'span',model.label.replaceAll('?',UNKNOWN))
}

export function renderGutterCell(doc,host,model){
  host.replaceChildren()
  if(model==null){host.dataset.state='unknown';host.textContent='?';host.title=UNKNOWN;return}
  host.dataset.state=model.state==null?'none':model.state
  host.dataset.count=String(model.count)
  host.textContent=model.count?String(model.count):''
  host.title=model.count?`${model.state} / ${model.roles.join(',')}`:''
}

// Decorations pinned to another file version are dropped, not displayed.
export function currentDecorations(data){
  return Array.isArray(data?.decorations)?data.decorations.filter(r=>r&&(r.version==null||r.version===data.version)):[]
}

// Logical line text is never altered; layers are separate attributes per segment.
export function renderDecoratedLine(doc,row,code,text,line,ranges,gutter=null){
  const {segments,diagnostics}=lineSegments(text,line,ranges)
  const invalid=new Set(diagnostics.map(d=>d.id))
  const info=decorateLines(ranges.filter(r=>!invalid.has(r.id)),line,line).get(line)
  code.replaceChildren()
  for(const seg of segments){
    if(!seg.text)continue
    const el=add(doc,code,'span',seg.text,{seg:''})
    if(seg.layers.length){
      el.dataset.layers=seg.layers.join(' ');el.dataset.ids=seg.ids.join(' ')
      el.dataset.top=seg.top==null?'unknown':seg.top
    }
  }
  if(!segments.some(s=>s.text))code.textContent=text
  row.dataset.decoPrimary=String(!!info?.primary)
  row.dataset.decoCount=String(info?.gutter??0)
  if(diagnostics.length)row.dataset.decoDiagnostic=diagnostics.map(d=>d.id).join(' ')
  if(gutter&&info)gutter.dataset.decoCount=String(info.gutter)
}

// Split existing decoration text nodes at lexical boundaries without changing
// source text or the decoration hierarchy. Dense lines remain plain text.
export function applyCodeSyntax(doc,code,tokens){
  if(!Array.isArray(tokens)||tokens.length>256)return false
  const children=[...code.childNodes];let offset=0,index=0
  for(const child of children){
    const text=child.textContent||'',end=offset+text.length
    const host=child.nodeType===3?doc.createDocumentFragment():child
    if(child.nodeType!==3)host.replaceChildren()
    let at=offset
    while(index<tokens.length&&tokens[index].end<=at)index++
    while(index<tokens.length&&tokens[index].start<end){
      const token=tokens[index],start=Math.max(at,token.start),stop=Math.min(end,token.end)
      if(start>at)host.append(doc.createTextNode(text.slice(at-offset,start-offset)))
      const span=doc.createElement('span');span.className='sv-'+token.kind
      span.textContent=text.slice(start-offset,stop-offset);host.append(span);at=stop
      if(token.end<=end)index++;else break
    }
    if(at<end)host.append(doc.createTextNode(text.slice(at-offset)))
    if(child.nodeType===3)code.replaceChild(host,child)
    offset=end
  }
  return true
}

export function renderSymbolPopup(doc,host,popup){
  host.replaceChildren()
  host.hidden=false
  host.dataset.status=popup.status
  if(popup.status!=='resolved'){
    add(doc,host,'p',`${UNKNOWN}: ${popup.name||''} (${popup.reason})`,{reason:popup.reason})
    return
  }
  add(doc,host,'p',`定義: ${popup.qualifiedName||UNKNOWN}`,{field:'definition'})
  add(doc,host,'p',`参照: ${popup.references.length}`,{field:'references'})
}

const spanOf=o=>({startLine:o.startLine,startColumn:o.startColumn,endLine:o.endLine,endColumn:o.endColumn})
// Keeps the macro call site apart from every definition target (docs/13 SV-AT-04, docs/69 CODE-D05/D06).
export function definitionTargets(result){
  if(!result||typeof result!=='object')return {status:'none',targets:[],callSite:null}
  const callSite=result.expansionSpan??null
  if(result.kind==='macro-unresolved')return {status:'unresolved',name:result.name,reason:result.reason,callSite,targets:[]}
  if(!result.span&&!(result.kind==='macro-expanded-source'&&result.origins?.length))
    return {status:'none',targets:[],callSite:null}
  const origins=result.kind==='macro-expanded-source'&&Array.isArray(result.origins)&&result.origins.length
    ?result.origins:[{artifactId:result.artifactId,...result.span}]
  const role=result.kind==='macro-source-candidate'?'マクロ定義候補（展開未評価）':result.kind==='macro-expanded-source'?'マクロ定義':'定義'
  return {status:'resolved',name:result.name,callSite,targets:origins.map((o,i)=>({
    artifactId:o.artifactId,span:spanOf(o),label:origins.length>1?`${role} ${i+1}/${origins.length}`:role}))}
}

export function setupCodeViewer(button,{request,snapshot,files,currentSnapshot=()=>snapshot.snapshotId,profileId}){
  if(!document.getElementById('code-viewer-styles')){
    const style=document.createElement('link');style.id='code-viewer-styles';style.rel='stylesheet'
    style.href=new URL('./code-viewer.css',import.meta.url).href;document.head.append(style)
  }
  const list=viewerFiles(files)
  const fileIndex=new Map(list.map((file,index)=>[file.id,{file,index}]))
  const dialog=document.createElement('dialog')
  dialog.id='code-viewer';dialog.className='decision-preview';dialog.setAttribute('aria-label','Code Viewer')
  dialog.innerHTML='<header><strong>Code Viewer</strong><select data-cv-file aria-label="ファイル"></select>'+
    '<span data-cv-picker hidden><input type="search" data-cv-file-query aria-label="ファイルを絞り込む"><button data-cv-file-prev>前の一覧</button><span data-cv-file-count></span><button data-cv-file-next>次の一覧</button></span>'+
    '<button data-cv-mode="full">全文</button><button data-cv-mode="focus">集中</button>'+
    '<button data-cv-back>戻る</button><button data-cv-forward>進む</button>'+
    '<button data-cv-fold aria-pressed="false">折り畳み</button><label><input type="checkbox" data-cv-follow>追従</label>'+
    '<span data-cv-focus hidden><input data-cv-start type="number" min="1" aria-label="開始行"><input data-cv-end type="number" min="1" aria-label="終了行"><button data-cv-apply>範囲</button></span>'+
    '<button data-cv-prev-page>前の頁</button><button data-cv-next-page>次の頁</button><button data-close>閉じる</button></header>'+
    '<div data-cv-toolbar></div><p role="status" data-cv-status></p><button data-cv-retry hidden>再試行</button>'+
    '<form data-cv-search><input type="search" maxlength="128" aria-label="原文検索"><button>検索</button><button type="button" data-cv-search-next>次の結果</button></form><div data-cv-results></div>'+
    '<div data-cv-location></div><div data-cv-anchors><button data-cv-prev-anchor>前のアンカー</button><button data-cv-next-anchor>次のアンカー</button>'+
    '<span data-anchor-pages hidden><button data-anchor-page-prev>前の範囲</button><span data-anchor-page-label></span><button data-anchor-page-next>次の範囲</button></span></div>'+
    '<section data-cv-columns hidden><form><label>列 <input type="number" min="1" required></label><button>表示</button>'+
    '<button type="button" data-col-prev>前</button><button type="button" data-col-next>次</button>'+
    '<button type="button" data-col-close>閉じる</button></form><p role="status"></p><pre></pre></section>'+
    '<div data-cv-body class="cv-body"></div><div data-cv-popup hidden></div>'
  document.body.append(dialog)
  const q=s=>dialog.querySelector(s)
  const select=q('[data-cv-file]'),toolbar=q('[data-cv-toolbar]'),status=q('[data-cv-status]'),location=q('[data-cv-location]')
  const body=q('[data-cv-body]'),popupHost=q('[data-cv-popup]'),focusBox=q('[data-cv-focus]')
  const decorationStatus=document.createElement('small')
  decorationStatus.setAttribute('role','status');body.before(decorationStatus)
  const anchorStatus=document.createElement('small')
  anchorStatus.setAttribute('role','status');body.before(anchorStatus)
  const decorationWindows=new WeakMap()
  const anchorWindows=new WeakMap()
  let anchorIndexJob=null
  function anchorWindow(data){
    const rows=data.anchors
    if(anchorIndexJob&&anchorIndexJob.rows!==rows){anchorIndexJob.controller.abort();anchorIndexJob=null}
    if(!Array.isArray(rows)||rows.length<2048){anchorStatus.textContent='';return null}
    const ready=anchorWindows.get(rows)
    if(ready){anchorStatus.textContent='';return ready}
    if(!anchorIndexJob){
      const controller=new AbortController(),job=anchorIndexJob={rows,controller}
      anchorStatus.textContent='アンカー表示を索引中…'
      buildAnchorWindow(rows,controller.signal).then(index=>{
        if(controller.signal.aborted)return
        anchorWindows.set(rows,index)
        if(anchorIndexJob===job)anchorIndexJob=null
        if(st.data===data&&data.anchors===rows)paint()
      }).catch(()=>{
        if(anchorIndexJob===job)anchorIndexJob=null
        if(!controller.signal.aborted)anchorStatus.textContent='アンカー表示の索引を取得できません。'
      })
    }
    return null
  }
  let decorationJob=null
  function decorationWindow(data){
    if(decorationJob&&decorationJob.data!==data){decorationJob.controller.abort();decorationJob=null}
    if((data.decorations?.length||0)<2048){decorationStatus.textContent='';return null}
    const ready=decorationWindows.get(data)
    if(ready){decorationStatus.textContent='';return ready}
    if(!decorationJob){
      const controller=new AbortController(),job=decorationJob={data,controller}
      decorationStatus.textContent='紐付け表示を索引中…'
      buildDecorationWindow(data,controller.signal).then(index=>{
        if(controller.signal.aborted)return
        decorationWindows.set(data,index)
        if(decorationJob===job)decorationJob=null
        if(st.data===data)paint()
      }).catch(error=>{
        if(decorationJob===job)decorationJob=null
        if(!controller.signal.aborted)decorationStatus.textContent='紐付け表示を取得できません。再表示してください。'
      })
    }
    return null
  }
  dialog.addEventListener('close',()=>{
    decorationJob?.controller.abort();decorationJob=null
    anchorIndexJob?.controller.abort();anchorIndexJob=null
  })
  // Keep the DOM bounded even for projects with thousands of source files.
  const pickerSize=100, largePicker=list.length>pickerSize
  const fileQuery=q('[data-cv-file-query]'), pickerSearch=largePicker?createFilePickerSearch(list):null
  let pickerPage=0, pickerMatches=list, pickerTimer=null
  q('[data-cv-picker]').hidden=!largePicker
  function renderPicker(selected=select.value||list[0]?.id){
    select.replaceChildren()
    const visible=pickerMatches.slice(pickerPage*pickerSize,(pickerPage+1)*pickerSize)
    const selectedFile=fileIndex.get(selected)?.file
    const options=selectedFile&&!visible.some(f=>f.id===selected)?[selectedFile,...visible]:visible
    for(const f of options){
      const o=document.createElement('option');o.value=f.id;o.textContent=`[${f.kind}] ${f.path}`;select.append(o)
    }
    if(selectedFile)select.value=selected
    q('[data-cv-file-prev]').disabled=pickerPage===0
    q('[data-cv-file-next]').disabled=(pickerPage+1)*pickerSize>=pickerMatches.length
    q('[data-cv-file-count]').textContent=pickerMatches.length?
      `${pickerPage*pickerSize+1}–${Math.min((pickerPage+1)*pickerSize,pickerMatches.length)} / ${pickerMatches.length}`:'0 件'
  }
  async function filterPicker(){
    const needle=fileQuery.value.trim().toLocaleLowerCase()
    const result=await pickerSearch.search(needle)
    if(!result||fileQuery.value.trim().toLocaleLowerCase()!==needle)return
    pickerMatches=result
    pickerPage=0;renderPicker()
  }
  function selectFile(id){
    const entry=fileIndex.get(id)
    if(!entry)return false
    if(largePicker){
      clearTimeout(pickerTimer)
      pickerSearch.cancel()
      if(fileQuery.value){fileQuery.value='';pickerMatches=list}
      pickerPage=Math.floor(entry.index/pickerSize);renderPicker(id)
    }else select.value=id
    return true
  }
  renderPicker()
  fileQuery.oninput=()=>{
    clearTimeout(pickerTimer);pickerSearch?.cancel()
    pickerTimer=setTimeout(filterPicker,150)
  }
  q('[data-cv-file-prev]').onclick=()=>{if(pickerPage>0){pickerPage--;renderPicker()}}
  q('[data-cv-file-next]').onclick=()=>{if((pickerPage+1)*pickerSize<pickerMatches.length){pickerPage++;renderPicker()}}
  const log=[]
  const record=entry=>{log.push(entry);if(log.length>200)log.shift();dialog.dataset.cvLog=JSON.stringify(log)}
  dialog.dataset.cvLog='[]'
  const st={mode:'full',first:1,focus:null,data:null,cursor:null,selectedAnchor:null,pinned:new Map()}
  const syntax=new WeakMap()
  const foldWindows=new WeakMap(),folded=new Map(),history=[]
  let historyIndex=-1,foldEnabled=false,foldRequest=null,searchRequest=null,searchCursor=null,searchTerm='',searchTarget=null
  let active=null,definitionRequest=null,pendingReveal=false,pendingAnchor=null,paintedData=null,pendingHistoryView=null
  let anchorRequest=null,anchorPages=[0],candidateRequest=null,extraAnchor=null
  const updateAnchorPages=()=>{
    const next=st.data?.anchorNext
    q('[data-anchor-pages]').hidden=anchorPages.length===1&&next==null
    q('[data-anchor-page-prev]').disabled=anchorPages.length===1
    q('[data-anchor-page-next]').disabled=next==null
    q('[data-anchor-page-label]').textContent=`アンカー範囲 ${anchorPages.length}`
  }
  const anchorPage=async(direction,selectEdge=false)=>{
    const data=st.data, cursor=direction>0?data?.anchorNext:anchorPages.at(-2)
    if(!data||cursor==null)return false
    anchorRequest?.abort()
    const controller=anchorRequest=new AbortController()
    try{
      const query=new URLSearchParams({first:String(data.window.first),size:String(data.window.last-data.window.first+1),anchorCursor:String(cursor)})
      const response=await request(`/api/code-viewer/${data.snapshotId}/${data.artifact}?${query}`,{signal:controller.signal})
      if(!response.ok)throw Error('アンカー範囲を取得できません。')
      const page=await response.json()
      if(controller.signal.aborted||st.data!==data||!acceptViewerResponse(page,data.snapshotId,data.artifact,data.profileId).ok||page.version!==data.version)return false
      if(direction>0)anchorPages.push(cursor);else anchorPages.pop()
      data.anchors=page.anchors;data.anchorNext=page.anchorNext
      st.selectedAnchor=null;extraAnchor=null;updateAnchorPages();paint();showLocation()
      if(selectEdge&&anchors().length)selectAnchor(anchors()[direction>0?0:anchors().length-1].id)
      return true
    }catch(error){if(error.name!=='AbortError')status.textContent=error.message;return false}
  }
  q('[data-anchor-page-prev]').onclick=()=>anchorPage(-1)
  q('[data-anchor-page-next]').onclick=()=>anchorPage(1)
  const columnPanel=q('[data-cv-columns]')
  let columnRequest=null,columnLine=null,columnStart=1,columnNext=null
  const closeColumns=()=>{columnRequest?.abort();columnPanel.hidden=true;columnLine=null}
  const showColumns=async(line,start=1)=>{
    const data=st.data
    if(!data||!Number.isSafeInteger(start)||start<1)return
    columnRequest?.abort()
    const controller=columnRequest=new AbortController()
    columnLine=line;columnPanel.hidden=false
    const status=columnPanel.querySelector('[role=status]'),pre=columnPanel.querySelector('pre')
    status.textContent='取得中…';pre.textContent=''
    columnPanel.querySelector('[data-col-next]').disabled=true
    try{
      const query=new URLSearchParams({artifact:data.artifact,hash:data.version,line:String(line),column:String(start)})
      const response=await request('/api/v1/source-columns?'+query,{signal:controller.signal,
        headers:{'X-SAEL-Session':snapshot.session||''}})
      if(!response.ok)throw Error('指定列を取得できません。')
      const result=await response.json()
      if(controller.signal.aborted||st.data!==data||currentSnapshot()!==data.snapshotId)return
      columnStart=start;columnNext=result.next
      columnPanel.querySelector('input').value=String(start)
      columnPanel.querySelector('[data-col-prev]').disabled=start===1
      columnPanel.querySelector('[data-col-next]').disabled=!columnNext
      const searchSpan=searchTarget?.artifactRef===data.artifact&&searchTarget.version===data.version&&searchTarget.line===line
        ?{startLine:line,endLine:line,startColumn:searchTarget.column,endColumn:searchTarget.column+searchTarget.length}:null
      const selected=anchors().find(a=>a.id===st.selectedAnchor)?.span
      const [before,hit,after]=columnHighlightParts(result.text,start,searchSpan||selected,line)
      pre.replaceChildren(document.createTextNode(before))
      if(hit){const mark=document.createElement('mark');mark.textContent=hit;pre.append(mark)}
      pre.append(document.createTextNode(after))
      status.textContent=`L${line} · 列 ${start} · 原文の部分表示`
    }catch(error){if(error.name!=='AbortError')status.textContent=error.message}
  }
  columnPanel.querySelector('form').onsubmit=event=>{event.preventDefault();showColumns(columnLine,Number(columnPanel.querySelector('input').value))}
  columnPanel.querySelector('[data-col-prev]').onclick=()=>showColumns(columnLine,Math.max(1,columnStart-4096))
  columnPanel.querySelector('[data-col-next]').onclick=()=>{if(columnNext)showColumns(columnLine,columnNext)}
  columnPanel.querySelector('[data-col-close]').onclick=closeColumns
  const revealColumn=target=>{
    const data=st.data,line=target?.line,column=target?.column||1
    if(data?.truncated?.includes(line)&&column>Array.from(data.lines[line-data.window.first]||'').length)
      showColumns(line,Math.max(1,column-24))
  }
  const anchors=()=>{
    const rows=Array.isArray(st.data?.anchors)?st.data.anchors:[]
    return extraAnchor&&!rows.some(a=>a.id===extraAnchor.id)?[...rows,extraAnchor]:rows
  }
  const showLocation=()=>renderLocationBar(document,location,sourceLocationBarModel(st.cursor,anchors(),st.selectedAnchor))
  const showToolbar=(state,data=st.data)=>renderToolbar(document,toolbar,codeToolbarModel({
    kind:data?.kind,file:data?.file,version:data?.version,profile:data?.profileId??profileId,scope:data?.scope,level:data?.level,state}))
  const captureHistoryView=()=>{
    const data=st.data,entry=history[historyIndex]
    if(!data||!entry||entry.artifactRef!==data.artifact)return
    entry.view={snapshotId:data.snapshotId,version:data.version,first:st.first,mode:st.mode,
      focus:st.focus?{...st.focus}:null,cursor:st.cursor?{...st.cursor}:null,anchor:st.selectedAnchor,
      scrollTop:body.scrollTop,scrollLeft:body.scrollLeft,foldEnabled,
      folds:[...(folded.get(foldKey(data))||new Map())].slice(0,1024)}
  }
  const restoreHistoryView=view=>{
    const data=st.data
    if(!view||!data||view.snapshotId!==data.snapshotId||view.version!==data.version)return false
    foldEnabled=view.foldEnabled===true
    q('[data-cv-fold]').setAttribute('aria-pressed',String(foldEnabled))
    folded.set(foldKey(data),new Map(view.folds||[]))
    if(folded.size>32)folded.delete(folded.keys().next().value)
    st.cursor=view.cursor;st.selectedAnchor=anchors().some(a=>a.id===view.anchor)?view.anchor:null
    paint();showLocation()
    body.scrollTop=view.scrollTop;body.scrollLeft=view.scrollLeft
    if(foldEnabled)loadFolds(data)
    return true
  }
  const remember=target=>{
    captureHistoryView()
    const last=history[historyIndex]
    if(last?.artifactRef===target.artifactRef&&last?.line===target.line&&
      (last?.column||1)===(target.column||1))return
    history.splice(historyIndex+1);history.push({...target});historyIndex=history.length-1
    if(history.length>100){history.shift();historyIndex--}
    updateHistory()
  }
  const updateHistory=()=>{
    q('[data-cv-back]').disabled=historyIndex<=0
    q('[data-cv-forward]').disabled=historyIndex>=history.length-1
  }
  const foldKey=data=>data.artifact+'/'+data.version
  const unfold=target=>{
    const ranges=folded.get(foldKey(st.data))
    if(!ranges)return false
    const expand=revealLine([...ranges].map(([start,end])=>({start,end})),target.line,null).expand
    for(const f of expand)ranges.delete(f.start)
    return expand.length>0
  }
  const goTo=(target,recordHistory=true)=>{
    if(!fileIndex.has(target?.artifactRef)||!Number.isSafeInteger(target.line)||target.line<1)return false
    const data=st.data, same=data?.artifact===target.artifactRef&&currentSnapshot()===data.snapshotId
    if(same&&target.line>data.totalLines)return false
    if(!same){searchRequest?.abort();searchCursor=null;results.replaceChildren();nextSearch.disabled=true}
    if(recordHistory)remember(target)
    const view=!recordHistory?target.view:null
    pendingHistoryView=null
    selectFile(target.artifactRef);st.mode='full';focusBox.hidden=true
    st.cursor={line:target.line,column:target.column||1};st.selectedAnchor=null;extraAnchor=null
    if(view&&view.snapshotId===currentSnapshot()){
      st.mode=view.mode==='focus'?'focus':'full';st.focus=view.focus
      focusBox.hidden=st.mode!=='focus'
      if(st.mode==='focus'&&st.focus){
        q('[data-cv-start]').value=String(st.focus.startLine)
        q('[data-cv-end]').value=String(st.focus.endLine)
      }
      st.first=view.first
      if(same&&data.version===view.version&&data.window.first===view.first){
        if(restoreHistoryView(view))return true
      }
      pendingHistoryView=view;pendingReveal=false
      if(!same)st.data=null
      load();return true
    }
    if(same&&target.line>=data.window.first&&target.line<=data.window.last){
      if(unfold(target))paint()
      showLocation()
      revealColumn(target)
      const row=body.querySelector(`[data-line="${target.line}"]`)
      if(row){const box=row.getBoundingClientRect(),viewport=body.getBoundingClientRect()
        if(box.top<viewport.top||box.bottom>viewport.bottom)row.scrollIntoView({block:'nearest'})}
    }else{
      st.first=Math.floor((target.line-1)/PAGE)*PAGE+1;pendingReveal=true
      if(!same)st.data=null
      load()
    }
    return true
  }
  const selectAnchor=(id,provided=null)=>{
    if(provided)extraAnchor=provided
    const a=anchors().find(x=>x.id===id)
    if(!a)return
    st.selectedAnchor=id;st.cursor={line:a.span.startLine,column:a.span.startColumn}
    revealColumn(st.cursor)
    unfold(st.cursor)
    paint();showLocation()
    const row=body.querySelector(`[data-line="${a.span.startLine}"]`)
    if(row){const box=row.getBoundingClientRect(),viewport=body.getBoundingClientRect()
      if(box.top<viewport.top||box.bottom>viewport.bottom)row.scrollIntoView({block:'nearest'})}
    record({op:'anchor',id})
  }
  const showCandidates=(line,column=null,selection=null)=>{
    popupHost.replaceChildren();popupHost.hidden=false
    candidateRequest?.abort()
    const addTrace=()=>{if(column&&st.data?.kind==='RTL'){
      const data=st.data,trace=add(document,popupHost,'button','比較画面で追跡')
      trace.onclick=()=>{dialog.close();window.dispatchEvent(new CustomEvent('sael:source-trace',
        {detail:{artifact:data.artifact,hash:data.version,line,column,endColumn:column+1}}))}
    }}
    const renderHits=(rows,provided=false)=>{
      const point=column==null?null:{startLine:line,startColumn:column,endLine:line,endColumn:column+1}
      const hits=selection||point?overlappingAnchors(rows,selection||point).anchors:gutterCandidates(rows,line)
      if(!hits.length)add(document,popupHost,'p',provided?'この範囲の候補はありません。':`${UNKNOWN}: 関連アンカーなし`)
      for(const a of hits){const b=add(document,popupHost,'button',`${a.id} / ${a.state} / ${a.role??UNKNOWN}`)
      b.title=(a.traceIds||[]).join(', ')||UNKNOWN
        b.onclick=()=>{popupHost.hidden=true;candidateRequest?.abort();selectAnchor(a.id,provided?a:null)}
      }
    }
    if(st.data?.anchorNext==null&&anchorPages.length===1&&
      (!selection||selection.endLine<=st.data?.window.last)){addTrace();renderHits(anchors());return}
    // The displayed anchor page may omit candidates on the clicked line.
    // Query that line directly and page the results independently.
    const data=st.data, last=selection?.endLine??line
    const loadCandidates=async(cursor=0,first=line)=>{
      const window=candidateWindow(first,last)
      if(!window)return
      const {size,nextFirst}=window
      candidateRequest?.abort()
      const controller=candidateRequest=new AbortController()
      popupHost.replaceChildren();add(document,popupHost,'p','関連アンカーを取得中…')
      try{
        const query=new URLSearchParams({first:String(first),size:String(size),anchorCursor:String(cursor)})
        if(column!=null)query.set('anchorColumn',String(column))
        const response=await request(`/api/code-viewer/${data.snapshotId}/${data.artifact}?${query}`,{signal:controller.signal})
        if(!response.ok)throw Error('関連アンカーを取得できません。')
        const page=await response.json()
        if(controller.signal.aborted||st.data!==data||popupHost.hidden||!acceptViewerResponse(page,data.snapshotId,data.artifact,data.profileId).ok||page.version!==data.version)return
        popupHost.replaceChildren();addTrace();renderHits(page.anchors||[],true)
        if(selection)add(document,popupHost,'p',`候補の検索範囲 L${first}–${first+size-1}`)
        if(page.anchorNext!=null){const more=add(document,popupHost,'button','次の候補')
          more.onclick=()=>loadCandidates(page.anchorNext,first)}
        else if(nextFirst!=null){const more=add(document,popupHost,'button','次の範囲')
          more.onclick=()=>loadCandidates(0,nextFirst)}
      }catch(error){if(error.name!=='AbortError')popupHost.textContent=error.message}
    }
    void loadCandidates()
  }
  body.addEventListener('pointerup',()=>queueMicrotask(()=>{
    const selection=window.getSelection()
    if(!selection||selection.isCollapsed||!selection.rangeCount)return
    const range=selection.getRangeAt(0)
    const position=(node,offset)=>{
      const element=node.nodeType===1?node:node.parentElement
      const code=element?.closest('[data-code]'),row=code?.closest('[data-line]')
      if(!row||!body.contains(row))return null
      const prefix=document.createRange();prefix.selectNodeContents(code);prefix.setEnd(node,offset)
      let column=1;for(const _ of prefix.toString())column++
      return {line:Number(row.dataset.line),column}
    }
    const start=position(range.startContainer,range.startOffset),end=position(range.endContainer,range.endOffset)
    if(start&&end)showCandidates(start.line,null,{startLine:start.line,startColumn:start.column,endLine:end.line,endColumn:end.column})
  }))
  const lookupDefinition=async(line,column,jump)=>{
    definitionRequest?.abort()
    const controller=definitionRequest=new AbortController(),data=st.data
    popupHost.hidden=false;popupHost.textContent='定義索引を確認中…'
    if(data?.kind!=='RTL'){popupHost.textContent=`${UNKNOWN}: この種別の定義索引はありません`;return}
    const query=new URLSearchParams({artifact:data.artifact,hash:data.version,line:String(line),column:String(column),deferred:'1'})
    try{
      let result=null
      for(let attempt=0;attempt<40;attempt++){
        const response=await request('/api/v1/sv-definition?'+query,{signal:controller.signal,
          headers:{'X-SAEL-Session':snapshot.session||''}})
        if(response.status!==202&&response.status!==429){
          if(!response.ok)throw Error('定義を取得できません。')
          result=await response.json();break
        }
        await new Promise((resolve,reject)=>{
          const abort=()=>{clearTimeout(timer);reject(new DOMException('Aborted','AbortError'))}
          const timer=setTimeout(()=>{controller.signal.removeEventListener('abort',abort);resolve()},750)
          controller.signal.addEventListener('abort',abort,{once:true})
        })
      }
      if(controller.signal.aborted||st.data!==data)return
      popupHost.replaceChildren()
      const model=definitionTargets(result)
      if(model.status==='unresolved'){
        add(document,popupHost,'p',`${UNKNOWN}: ${model.name} のマクロ定義を解決できません（${model.reason}）。定義へは移動しません。`,{field:'unresolved'})
        if(model.callSite)add(document,popupHost,'p',`呼出 L${model.callSite.startLine}:${model.callSite.startColumn}`,{field:'call-site'})
        return
      }
      if(model.status!=='resolved'||!model.targets.length){popupHost.textContent=`${UNKNOWN}: 一意に解決できる定義がありません。`;return}
      if(model.callSite)add(document,popupHost,'p',`呼出 L${model.callSite.startLine}:${model.callSite.startColumn}`,{field:'call-site'})
      const go=t=>{
        const target=t.artifactId||data.artifact
        if(!fileIndex.has(target)){popupHost.textContent=`${UNKNOWN}: 定義ファイルが表示対象にありません。`;return}
        popupHost.hidden=true;goTo({artifactRef:target,line:t.span.startLine,column:t.span.startColumn})
      }
      for(const t of model.targets)add(document,popupHost,'button',`${model.name||'定義'} / ${t.label} / ${t.artifactId||data.artifact} L${t.span.startLine}`).onclick=()=>go(t)
      if(jump&&model.targets.length===1)go(model.targets[0])
    }catch(error){if(!controller.signal.aborted)popupHost.textContent=error.message}
  }
  const paint=()=>{
    const data=st.data
    body.dataset.folding=String(foldEnabled)
    const restoreFocus=paintedData===data?captureKeyedFocus(body):()=>false
    paintedData=data
    const scrollTop=body.scrollTop,scrollLeft=body.scrollLeft
    body.replaceChildren()
    const closed=folded.get(foldKey(data))||new Map()
    const foldItems=new Map((foldEnabled?foldWindows.get(data)||[]:[]).map(f=>[f.line,f]))
    const intervals=foldEnabled?[...closed].sort((a,b)=>a[0]-b[0]):[]
    let foldIndex=0,hiddenThrough=0
    const fileCoverage=data.kind==='RTL'?currentCoverageGutter(currentSnapshot(),profileId??snapshot.profileId)[data.artifact]:null
    const indexed=decorationWindow(data)
    const supplied=indexed?.ranges||((data.decorations?.length||0)<2048?currentDecorations(data):[])
    const suppliedByLine=indexDecorations(indexed?indexed.query(data.window.first,data.window.last):supplied,
      data.window.first,data.window.last)
    // Count distinct loaded ranges inside a folded block without expanding it.
    // Anchor pages may be incomplete, so keep that uncertainty visible.
    const anchorIndex=anchorWindow(data), largeAnchors=(data.anchors?.length||0)>=2048
    const anchorsIn=(first,last)=>{
      if(!largeAnchors)return anchors().filter(a=>a.startLine<=last&&a.endLine>=first)
      const rows=anchorIndex?.query(first,last)||[]
      if(extraAnchor&&extraAnchor.startLine<=last&&extraAnchor.endLine>=first&&!rows.some(a=>a.id===extraAnchor.id))rows.push(extraAnchor)
      return rows
    }
    const hiddenRanges=fold=>{
      let count=0,selected=false
      // Query only the folded interval; a large response may have many
      // unrelated decorations. Keep the original ID-based deduplication.
      const ranges=new Map()
      for(const a of anchorsIn(fold.line,fold.endLine))if(a.span)ranges.set(a.id,a.span)
      for(const r of indexed?indexed.query(fold.line,fold.endLine):supplied)if(r.span)ranges.set(r.id,r.span)
      for(const [id,span] of ranges){
        if(span.startLine<=fold.endLine&&span.endLine>fold.line){
          count++;selected||=id===st.selectedAnchor
        }
      }
      return {count,selected,partial:largeAnchors&&!anchorIndex||data.anchors==null||data.anchorNext!=null||
        fold.endLine>data.window.last||anchorPages.length>1}
    }
    const byLine=new Map()
    for(const a of anchorsIn(data.window.first,data.window.last))for(let n=Math.max(a.startLine,data.window.first);n<=Math.min(a.endLine,data.window.last);n++){
      if(!byLine.has(n))byLine.set(n,[])
      byLine.get(n).push(a)
    }
    data.lines.forEach((text,i)=>{
      const line=data.window.first+i
      const row=add(document,body,'div','',{line:String(line)})
      while(foldIndex<intervals.length&&intervals[foldIndex][0]<line){
        hiddenThrough=Math.max(hiddenThrough,intervals[foldIndex++][1])
      }
      if(line<=hiddenThrough){row.hidden=true;return}
      const gutter=add(document,row,'button','',{gutter:''})
      gutter.dataset.focusKey='gutter:'+line
      gutter.setAttribute('aria-label',`L${line} 関連アンカー`)
      renderGutterCell(document,gutter,Array.isArray(data.anchors)&&(!largeAnchors||anchorIndex)?traceGutterModel(byLine.get(line)||[],line):null)
      gutter.onclick=()=>showCandidates(line)
      const lineNo=add(document,row,'span',String(line),{lineNo:''})
      const fold=foldItems.get(line)
      if(fold){
        const toggle=add(document,lineNo,'button',closed.has(line)?'▸':'▾',{foldLine:String(line)})
        toggle.dataset.focusKey='fold:'+line
        toggle.setAttribute('aria-label',`${fold.name} L${line} 折り畳み`)
        toggle.setAttribute('aria-expanded',String(!closed.has(line)))
        toggle.onclick=()=>{
          let ranges=folded.get(foldKey(data))
          if(!ranges){ranges=new Map();folded.set(foldKey(data),ranges)
            if(folded.size>32)folded.delete(folded.keys().next().value)}
          if(ranges.has(line))ranges.delete(line);else ranges.set(line,fold.endLine)
          paint()
        }
        if(closed.has(line)){
          const info=hiddenRanges(fold)
          if(info.count||info.partial){
            const badge=add(document,lineNo,'button',`関連 ${info.count}${info.partial?'+':''}`,{foldRelated:String(line)})
            badge.dataset.focusKey='fold-related:'+line
            badge.title='読み込み済みの折り畳み内関連範囲。クリックして展開'
            if(info.selected)badge.dataset.selected='true'
            badge.onclick=()=>toggle.click()
          }
        }
      }
      if(fileCoverage){
        row.dataset.coverage='true'
        const labels=METRICS.filter(k=>fileCoverage[line]?.[k]).map(k=>`${k} ${GUTTER_MARK[fileCoverage[line][k]]}`)
        add(document,row,'span',labels.join(' / '),{coverageLabel:''})
      }
      const code=add(document,row,'span',text,{code:''})
      if(data.truncated?.includes(line)){
        const more=add(document,row,'button','列を開く…',{columnMore:String(line)})
        more.onclick=()=>showColumns(line,1)
      }
      const searchDecoration=searchTarget?.artifactRef===data.artifact&&searchTarget.version===data.version&&searchTarget.line===line
        ?[{id:'search',layer:'search',span:{startLine:line,endLine:line,startColumn:searchTarget.column,
          endColumn:searchTarget.column+searchTarget.length}}]:[]
      const decorations=[...(suppliedByLine.get(line)||[]),...searchDecoration,...(byLine.get(line)||[]).map(a=>({id:a.id,span:a.span,
        layer:a.id===st.selectedAnchor?'primary':'secondary'}))]
      if(decorations.length)renderDecoratedLine(document,row,code,text,line,decorations,gutter)
      const tokens=syntax.get(data)?.[i]
      if(tokens)applyCodeSyntax(document,code,tokens)
      const columnOf=event=>{
        const caret=event&&document.caretRangeFromPoint?.(event.clientX,event.clientY)
        if(caret&&code.contains(caret.startContainer)){
          const range=document.createRange();range.selectNodeContents(code);range.setEnd(caret.startContainer,caret.startOffset)
          let count=1;for(const _ of range.toString())count++;return count
        }
        const sel=window.getSelection?.()
        if(!sel||!sel.anchorNode||!code.contains(sel.anchorNode))return 1
        const range=document.createRange();range.selectNodeContents(code);range.setEnd(sel.anchorNode,sel.anchorOffset)
        let count=1;for(const _ of text.slice(0,range.toString().length))count++;return count
      }
      code.onclick=event=>{
        if(!window.getSelection()?.isCollapsed)return
        const column=columnOf(event)
        st.cursor={line,column};showLocation();record({op:'cursor',line,column})
        if(event.ctrlKey||event.metaKey)lookupDefinition(line,column,true)
        else if((byLine.get(line)||[]).length||data.kind==='RTL'&&(utf16Index(text,column)??text.length)<text.length)showCandidates(line,column)
      }
      code.ondblclick=event=>{
        const column=columnOf(event)
        const word=wordAt(text,(utf16Index(text,column)??0)+1)
        st.cursor={line,column};showLocation()
        lookupDefinition(line,column,false);record({op:'symbol',word})
      }
    })
    body.scrollTop=scrollTop;body.scrollLeft=scrollLeft
    restoreFocus()
  }
  const colorWindow=async(data,controller)=>{
    // Bound lexical work and DOM size for generated, very long source lines.
    // A truncated line may change the lexer state in its omitted tail.
    if(data.truncated?.length||data.lines.some(line=>line.length>16384)||data.lines.reduce((n,line)=>n+line.length,0)>131072){
      dialog.dataset.cvSyntax='partial';return
    }
    try{
      const query=new URLSearchParams({artifact:data.artifact,hash:data.version,first:String(data.window.first)})
      const response=await request('/api/v1/sv-context?'+query,{signal:controller.signal,
        headers:{'X-SAEL-Session':snapshot.session||''}})
      if(!response.ok)throw Error('Syntax context unavailable')
      const context=await response.json()
      const analysis=await prepareSvAnalysis(data.lines,context,controller.signal)
      if(controller.signal.aborted||st.data!==data||currentSnapshot()!==data.snapshotId)return
      let budget=4096,partial=!!analysis.denseRows?.some(Boolean)
      const rows=analysis.tokens.map(tokens=>{
        const count=ArrayBuffer.isView(tokens)?tokens.length/3:tokens.length
        if(count>256||count>budget){partial=true;return null}
        budget-=count
        return ArrayBuffer.isView(tokens)?Array.from({length:count},(_,i)=>({start:tokens[i*3],end:tokens[i*3+1],kind:tokenKinds[tokens[i*3+2]]})):tokens
      })
      syntax.set(data,rows)
      // Color the mounted lines in place. Repainting the window here would
      // replace focused controls and interrupt text selection during review.
      const applyWindowSyntax=()=>{
        if(controller.signal.aborted||st.data!==data||currentSnapshot()!==data.snapshotId)return
        const selection=document.getSelection()
        if(selection&&!selection.isCollapsed&&selection.rangeCount&&selection.getRangeAt(0).intersectsNode(body)){
          dialog.dataset.cvSyntax='pending'
          document.addEventListener('selectionchange',applyWindowSyntax,{signal:controller.signal})
          return
        }
        document.removeEventListener('selectionchange',applyWindowSyntax)
        for(const row of body.querySelectorAll('[data-line]')){
          const code=row.querySelector('[data-code]'),tokens=rows[Number(row.dataset.line)-data.window.first]
          if(code&&tokens&&!code.querySelector('.sv-keyword, [class^="sv-"]'))applyCodeSyntax(document,code,tokens)
        }
        dialog.dataset.cvSyntax=partial?'partial':'ready'
      }
      applyWindowSyntax()
    }catch(error){if(!controller.signal.aborted&&st.data===data)dialog.dataset.cvSyntax='unknown'}
  }
  const loadFolds=async data=>{
    foldRequest?.abort()
    if(!foldEnabled||data.kind!=='RTL'||foldWindows.has(data))return
    const controller=foldRequest=new AbortController()
    try{
      const query=new URLSearchParams({artifact:data.artifact,hash:data.version,
        first:String(data.window.first),last:String(data.window.last)})
      const response=await request('/api/v1/sv-fold-window?'+query,{signal:controller.signal,
        headers:{'X-SAEL-Session':snapshot.session||''}})
      if(!response.ok)throw Error('折り畳み境界を取得できません。再試行できます。')
      const result=await response.json()
      if(controller.signal.aborted||st.data!==data||!foldEnabled)return
      foldWindows.set(data,(result.items||[]).filter(f=>Number.isSafeInteger(f.line)&&Number.isSafeInteger(f.endLine)&&f.endLine>f.line))
      dialog.dataset.cvFold=result.overflow?'partial':'ready';paint()
    }catch(error){if(!controller.signal.aborted&&st.data===data){dialog.dataset.cvFold='unknown';status.textContent=error.message}}
  }
  const load=async()=>{
    closeColumns()
    anchorRequest?.abort();candidateRequest?.abort();anchorPages=[0];extraAnchor=null
    const searchControls=q('[data-cv-search]').querySelectorAll('input,button:not([data-cv-search-next])')
    nextSearch.disabled=true
    for(const control of searchControls)control.disabled=true
    definitionRequest?.abort();popupHost.hidden=true
    active?.abort()
    const controller=active=new AbortController(),asked=currentSnapshot(),artifact=select.value
    if(!artifact){status.textContent=`${UNKNOWN}: RTL/UVM/SVA ファイルがありません`;showToolbar('unknown',null);return}
    let first=st.first,size=PAGE
    if(st.mode==='focus'){
      const f=st.focus
      if(!f||f.diagnostic){status.textContent=`${UNKNOWN}: 範囲が不正です`;return}
      first=Math.max(f.startLine,st.first);size=Math.min(PAGE,f.endLine-first+1)
    }
    status.textContent='取得中…';showToolbar('loading',st.data);dialog.dataset.cvStale='true'
    q('[data-cv-retry]').hidden=true;body.inert=true
    try{
      const response=await request(`/api/code-viewer/${asked}/${artifact}?first=${first}&size=${size}`,{signal:controller.signal})
      if(!response.ok)throw new Error(response.status===409?'スナップショットを再読込してください':response.status===400?'範囲が不正です':'取得できません')
      const data=await response.json()
      if(controller.signal.aborted||asked!==currentSnapshot())return
      if(!acceptViewerResponse(data,asked,artifact,profileId??snapshot.profileId).ok)throw new Error('版が一致しない応答を破棄しました')
      const pinned=st.pinned.get(artifact)
      if(pinned&&pinned!==data.version){showToolbar('stale',data);status.textContent='ファイルの版が変わりました。再読込してください';st.pinned.delete(artifact);q('[data-cv-retry]').hidden=false;return}
      st.pinned.set(artifact,data.version)
      for(const control of searchControls)control.disabled=false
      st.data=data;dialog.dataset.cvStale='false';dialog.dataset.cvVersion=data.version;dialog.dataset.cvKind=data.kind;dialog.dataset.cvMode=st.mode
      updateAnchorPages()
      dialog.dataset.cvFirst=String(data.window.first);dialog.dataset.cvLast=String(data.window.last);dialog.dataset.cvTotal=String(data.totalLines)
      if(pendingAnchor){
        st.selectedAnchor=pendingAnchor.id;st.cursor={line:pendingAnchor.line,column:pendingAnchor.column}
        pendingAnchor=null
      }
      if(pendingReveal&&st.cursor)unfold(st.cursor)
      if(historyIndex<0)remember({artifactRef:artifact,line:st.cursor?.line||first})
      body.inert=false
      showToolbar('ready',data);paint();showLocation()
      dialog.dataset.cvSyntax='loading';colorWindow(data,controller)
      if(foldEnabled)loadFolds(data)
      if(pendingReveal&&st.cursor){
        body.querySelector(`[data-line="${st.cursor.line}"]`)?.scrollIntoView({block:'nearest'})
        revealColumn(st.cursor)
        pendingReveal=false
      }
      if(pendingHistoryView){
        const view=pendingHistoryView;pendingHistoryView=null
        if(!restoreHistoryView(view)&&st.cursor)
          body.querySelector(`[data-line="${st.cursor.line}"]`)?.scrollIntoView({block:'nearest'})
      }
      status.textContent=st.mode==='focus'
        ?`集中: ${data.file} L${data.window.first}-${data.window.last} (原ファイル ${data.totalLines} 行の範囲参照・編集不可)`
        :`全文: ${data.file} L${data.window.first}-${data.window.last} / ${data.totalLines} 行 (read-only)`
      if(data.anchors==null)status.textContent+=` / アンカー・scope・level: ${UNKNOWN}`
      record({op:'load',artifact,mode:st.mode,first:data.window.first,last:data.window.last})
    }catch(error){
      if(error.name!=='AbortError'){status.textContent=error.message;showToolbar('error',st.data);q('[data-cv-retry]').hidden=false}
    }
  }
  q('[data-cv-retry]').onclick=load
  const results=q('[data-cv-results]'),nextSearch=q('[data-cv-search-next]')
  const search=async cursor=>{
    const data=st.data,term=searchTerm
    searchRequest?.abort();searchCursor=null;nextSearch.disabled=true
    if(!data||!term)return
    const controller=searchRequest=new AbortController()
    results.textContent='検索中…'
    try{
      let page,position=cursor
      // A bounded server page can contain no hits and still have a cursor.
      // Advance a few pages automatically, then offer explicit continuation.
      for(let i=0;i<8;i++){
        const query=new URLSearchParams({artifact:data.artifact,hash:data.version,term,
          line:String(position?.line||1),column:String(position?.column||1)})
        const response=await request('/api/v1/source-search?'+query,{signal:controller.signal,
          headers:{'X-SAEL-Session':snapshot.session||''}})
        if(!response.ok)throw Error('検索できません。再試行できます。')
        page=await response.json()
        if(controller.signal.aborted||page.items.length||!page.next)break
        if(position&&position.line===page.next.line&&position.column===page.next.column)throw Error('検索位置が進みません。')
        position=page.next
      }
      if(controller.signal.aborted||currentSnapshot()!==data.snapshotId)return
      results.replaceChildren();searchCursor=page.next;nextSearch.disabled=!searchCursor
      if(!page.items.length)results.textContent=page.next?'未検索の範囲があります。次の結果で継続できます。':'一致なし'
      for(const item of page.items){
        const b=add(document,results,'button',`L${item.line}:${item.column} ${item.preview}`)
        b.onclick=()=>{
          searchTarget={artifactRef:data.artifact,version:data.version,line:item.line,column:item.column,length:[...term].length}
          goTo({artifactRef:data.artifact,line:item.line,column:item.column})
          if(st.data?.artifact===data.artifact)paint()
        }
      }
    }catch(error){if(!controller.signal.aborted)results.textContent=error.message}
  }
  q('[data-cv-search]').onsubmit=event=>{
    event.preventDefault();searchTerm=q('[data-cv-search] input').value
    searchTarget=null;if(st.data)paint();search(null)
  }
  nextSearch.onclick=()=>{if(searchCursor)search(searchCursor)}
  nextSearch.disabled=true
  q('[data-cv-fold]').onclick=()=>{
    foldEnabled=!foldEnabled;foldRequest?.abort()
    q('[data-cv-fold]').setAttribute('aria-pressed',String(foldEnabled))
    if(st.data){paint();if(foldEnabled)loadFolds(st.data)}
  }
  for(const [selector,delta] of [['[data-cv-back]',-1],['[data-cv-forward]',1]])q(selector).onclick=()=>{
    const next=historyIndex+delta
    if(next<0||next>=history.length)return
    captureHistoryView()
    if(goTo(history[next],false)){historyIndex=next;updateHistory()}
  }
  updateHistory()
  select.onchange=()=>{
    searchRequest?.abort();results.replaceChildren();searchCursor=null;searchTarget=null;nextSearch.disabled=true
    remember({artifactRef:select.value,line:1});pendingAnchor=null;pendingHistoryView=null;pendingReveal=false;st.first=1;st.data=null
    st.cursor=null;st.selectedAnchor=null;popupHost.hidden=true;load()
  }
  for(const b of dialog.querySelectorAll('[data-cv-mode]'))b.onclick=()=>{
    st.mode=b.dataset.cvMode;focusBox.hidden=st.mode!=='focus'
    if(st.mode==='full'){st.focus=null;st.first=1;load()}else status.textContent='集中する行範囲を指定してください'
  }
  q('[data-cv-apply]').onclick=()=>{
    const s=Number(q('[data-cv-start]').value),e=Number(q('[data-cv-end]').value)
    st.focus=focusRange(select.value,{startLine:s,endLine:e},st.data?.totalLines)
    if(!st.focus.diagnostic)st.first=st.focus.startLine
    record({op:'focus',...(st.focus.diagnostic?{diagnostic:st.focus.diagnostic}:{startLine:s,endLine:e})})
    load()
  }
  q('[data-cv-prev-page]').onclick=()=>{
    const min=st.mode==='focus'?(st.focus?.startLine??1):1
    if(st.first>min){st.first=Math.max(min,st.first-PAGE);load()}
  }
  q('[data-cv-next-page]').onclick=()=>{
    const max=st.mode==='focus'?(st.focus?.endLine??0):(st.data?.totalLines??0)
    if(st.data&&st.first+PAGE<=max){st.first+=PAGE;load()}
  }
  for(const [sel,dir] of [['[data-cv-prev-anchor]',-1],['[data-cv-next-anchor]',1]])q(sel).onclick=()=>{
    const current=anchors(), index=current.findIndex(a=>a.id===st.selectedAnchor)
    if(index<0&&current.length){
      selectAnchor(current[dir>0?0:current.length-1].id);return
    }
    const next=index<0?null:current[index+dir]
    const neighbor=st.data?.anchorNeighbors?.[dir<0?'before':'after']
    if(next){selectAnchor(next.id);return}
    if((dir>0&&st.data?.anchorNext!=null)||(dir<0&&anchorPages.length>1)){anchorPage(dir,true);return}
    if(neighbor){
      if(st.mode==='focus'&&(neighbor.line<st.focus.startLine||neighbor.line>st.focus.endLine)){
        status.textContent='集中範囲外のアンカーです';return
      }
      pendingAnchor=neighbor;pendingReveal=true
      st.first=st.mode==='focus'
        ?Math.max(st.focus.startLine,st.focus.startLine+Math.floor((neighbor.line-st.focus.startLine)/PAGE)*PAGE)
        :Math.floor((neighbor.line-1)/PAGE)*PAGE+1
      load();return
    }
    const id=stepAnchor(current,st.selectedAnchor,dir)
    if(id==null){status.textContent=`${UNKNOWN}: アンカーがありません`;return}
    selectAnchor(id)
  }
  q('[data-close]').onclick=()=>dialog.close()
  window.addEventListener('sael:coverage-gutter',()=>{if(st.data&&dialog.open)paint()})
  const reveal=target=>{
    if(fileIndex.get(target?.artifactRef)?.file.kind!=='RTL')return false
    if(!dialog.open)dialog.showModal()
    return goTo(target)
  }
  window.addEventListener('sael:source-jump',event=>{
    // Following a source selection must never open a closed modal or steal focus.
    if(!dialog.open||!q('[data-cv-follow]').checked)return
    const d=event.detail
    if(d?.snapshotId&&d.snapshotId!==currentSnapshot())return
    if(d?.sourceContext&&(d.sourceContext.snapshotId!==currentSnapshot()||
      d.sourceContext.profileId!==(profileId??snapshot.profileId)||
      (d.sourceContext.projectId&&d.sourceContext.projectId!==snapshot.projectId)))return
    if(!sourceJumpMatchesArtifact(d,fileIndex.get(d?.artifact)?.file))return
    if(d?.span)reveal({artifactRef:d.artifact,line:d.span.startLine,column:d.span.startColumn})
  })
  dialog.addEventListener('close',()=>{active?.abort();foldRequest?.abort();searchRequest?.abort();definitionRequest?.abort();anchorRequest?.abort();candidateRequest?.abort();closeColumns()})
  button.onclick=()=>{dialog.showModal();load()}
  return reveal
}
