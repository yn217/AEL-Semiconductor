// Shared read-only code viewer UI for RTL/UVM/SVA (docs/69 6.1). Renders the pure models of rtl-viewer.mjs.
// Unknown values (scope, level, anchors, definitions) are shown as 未判定, never as confirmed values.
import {codeToolbarModel,sourceLocationBarModel,stepAnchor,traceGutterModel,symbolPopupModel,focusRange,lineSegments,decorateLines,utf16Index,indexDecorations} from './rtl-viewer.mjs'
import {currentCoverageGutter,GUTTER_MARK,METRICS} from '../coverage/code-coverage.mjs'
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

export function viewerFiles(files){
  const kinds={rtl:'RTL',uvm:'UVM',test:'UVM',sva:'SVA'}
  return files.filter(f=>kinds[f.artifactKind]&&/\.(sv|svh|v|vh)$/i.test(f.path)).map(f=>({id:f.id,path:f.path,kind:kinds[f.artifactKind]}))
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
  if(!result.span)return {status:'none',targets:[],callSite:null}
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
  const dialog=document.createElement('dialog')
  dialog.id='code-viewer';dialog.className='decision-preview';dialog.setAttribute('aria-label','Code Viewer')
  dialog.innerHTML='<header><strong>Code Viewer</strong><select data-cv-file aria-label="ファイル"></select>'+
    '<button data-cv-mode="full">全文</button><button data-cv-mode="focus">集中</button>'+
    '<span data-cv-focus hidden><input data-cv-start type="number" min="1" aria-label="開始行"><input data-cv-end type="number" min="1" aria-label="終了行"><button data-cv-apply>範囲</button></span>'+
    '<button data-cv-prev-page>前の頁</button><button data-cv-next-page>次の頁</button><button data-close>閉じる</button></header>'+
    '<div data-cv-toolbar></div><p role="status" data-cv-status></p>'+
    '<div data-cv-location></div><div data-cv-anchors><button data-cv-prev-anchor>前のアンカー</button><button data-cv-next-anchor>次のアンカー</button></div>'+
    '<div data-cv-body class="cv-body"></div><div data-cv-popup hidden></div>'
  document.body.append(dialog)
  const q=s=>dialog.querySelector(s)
  const select=q('[data-cv-file]'),toolbar=q('[data-cv-toolbar]'),status=q('[data-cv-status]'),location=q('[data-cv-location]')
  const body=q('[data-cv-body]'),popupHost=q('[data-cv-popup]'),focusBox=q('[data-cv-focus]')
  for(const f of list){const o=document.createElement('option');o.value=f.id;o.textContent=`[${f.kind}] ${f.path}`;select.append(o)}
  const log=[]
  const record=entry=>{log.push(entry);dialog.dataset.cvLog=JSON.stringify(log)}
  dialog.dataset.cvLog='[]'
  const st={mode:'full',first:1,focus:null,data:null,cursor:null,selectedAnchor:null,pinned:new Map()}
  let active=null,definitionRequest=null,pendingReveal=false,pendingAnchor=null
  const anchors=()=>Array.isArray(st.data?.anchors)?st.data.anchors:[]
  const showLocation=()=>renderLocationBar(document,location,sourceLocationBarModel(st.cursor,anchors(),st.selectedAnchor))
  const showToolbar=(state,data=st.data)=>renderToolbar(document,toolbar,codeToolbarModel({
    kind:data?.kind,file:data?.file,version:data?.version,profile:data?.profileId??profileId,scope:data?.scope,level:data?.level,state}))
  const selectAnchor=id=>{
    const a=anchors().find(x=>x.id===id)
    if(!a)return
    st.selectedAnchor=id;st.cursor={line:a.span.startLine,column:a.span.startColumn}
    paint();showLocation()
    const row=body.querySelector(`[data-line="${a.span.startLine}"]`)
    if(row){const box=row.getBoundingClientRect(),viewport=body.getBoundingClientRect()
      if(box.top<viewport.top||box.bottom>viewport.bottom)row.scrollIntoView({block:'nearest'})}
    record({op:'anchor',id})
  }
  const showCandidates=line=>{
    const hits=anchors().filter(a=>a.startLine<=line&&a.endLine>=line)
    popupHost.replaceChildren();popupHost.hidden=false
    if(!hits.length){add(document,popupHost,'p',`${UNKNOWN}: 関連アンカーなし`);return}
    for(const a of hits){const b=add(document,popupHost,'button',`${a.id} / ${a.state} / ${a.role??UNKNOWN}`)
      b.onclick=()=>{popupHost.hidden=true;selectAnchor(a.id)}}
  }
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
        if(!list.some(f=>f.id===target)){popupHost.textContent=`${UNKNOWN}: 定義ファイルが表示対象にありません。`;return}
        select.value=target;st.mode='full';focusBox.hidden=true;st.first=Math.floor((t.span.startLine-1)/PAGE)*PAGE+1
        st.cursor={line:t.span.startLine,column:t.span.startColumn};st.selectedAnchor=null
        pendingReveal=true
        popupHost.hidden=true;load()
      }
      for(const t of model.targets)add(document,popupHost,'button',`${model.name||'定義'} / ${t.label} / ${t.artifactId||data.artifact} L${t.span.startLine}`).onclick=()=>go(t)
      if(jump)go(model.targets[0])
    }catch(error){if(!controller.signal.aborted)popupHost.textContent=error.message}
  }
  const paint=()=>{
    const data=st.data
    body.replaceChildren()
    const fileCoverage=data.kind==='RTL'?currentCoverageGutter(currentSnapshot(),profileId??snapshot.profileId)[data.artifact]:null
    const suppliedByLine=indexDecorations(currentDecorations(data),data.window.first,data.window.last)
    const byLine=new Map()
    for(const a of anchors())for(let n=Math.max(a.startLine,data.window.first);n<=Math.min(a.endLine,data.window.last);n++){
      if(!byLine.has(n))byLine.set(n,[])
      byLine.get(n).push(a)
    }
    data.lines.forEach((text,i)=>{
      const line=data.window.first+i
      const row=add(document,body,'div','',{line:String(line)})
      const gutter=add(document,row,'button','',{gutter:''})
      gutter.setAttribute('aria-label',`L${line} 関連アンカー`)
      renderGutterCell(document,gutter,Array.isArray(data.anchors)?traceGutterModel(byLine.get(line)||[],line):null)
      gutter.onclick=()=>showCandidates(line)
      add(document,row,'span',String(line),{lineNo:''})
      if(fileCoverage){
        row.dataset.coverage='true'
        const labels=METRICS.filter(k=>fileCoverage[line]?.[k]).map(k=>`${k} ${GUTTER_MARK[fileCoverage[line][k]]}`)
        add(document,row,'span',labels.join(' / '),{coverageLabel:''})
      }
      const code=add(document,row,'span',text,{code:''})
      const decorations=[...(suppliedByLine.get(line)||[]),...(byLine.get(line)||[]).map(a=>({id:a.id,span:a.span,
        layer:a.id===st.selectedAnchor?'primary':'secondary'}))]
      if(decorations.length)renderDecoratedLine(document,row,code,text,line,decorations,gutter)
      const columnOf=event=>{
        const caret=event&&document.caretRangeFromPoint?.(event.clientX,event.clientY)
        if(caret&&code.contains(caret.startContainer)){
          const range=document.createRange();range.selectNodeContents(code);range.setEnd(caret.startContainer,caret.startOffset)
          return [...range.toString()].length+1
        }
        const sel=window.getSelection?.()
        if(!sel||!sel.anchorNode||!code.contains(sel.anchorNode))return 1
        const range=document.createRange();range.selectNodeContents(code);range.setEnd(sel.anchorNode,sel.anchorOffset)
        return [...text.slice(0,range.toString().length)].length+1
      }
      code.onclick=event=>{
        const column=columnOf(event)
        st.cursor={line,column};showLocation();record({op:'cursor',line,column})
        if(event.ctrlKey||event.metaKey)lookupDefinition(line,column,true)
      }
      code.ondblclick=event=>{
        const column=columnOf(event)
        const word=wordAt(text,(utf16Index(text,column)??0)+1)
        st.cursor={line,column};showLocation()
        lookupDefinition(line,column,false);record({op:'symbol',word})
      }
    })
  }
  const load=async()=>{
    definitionRequest?.abort();popupHost.hidden=true
    active?.abort()
    const controller=active=new AbortController(),asked=currentSnapshot(),artifact=select.value
    if(!artifact){status.textContent=`${UNKNOWN}: RTL/UVM/SVA ファイルがありません`;showToolbar('unknown',null);return}
    let first=st.first,size=PAGE
    if(st.mode==='focus'){
      const f=st.focus
      if(!f||f.diagnostic){status.textContent=`${UNKNOWN}: 範囲が不正です`;body.replaceChildren();return}
      first=Math.max(f.startLine,st.first);size=Math.min(PAGE,f.endLine-first+1)
    }
    status.textContent='取得中…';showToolbar('loading',st.data);dialog.dataset.cvStale='true'
    try{
      const response=await request(`/api/code-viewer/${asked}/${artifact}?first=${first}&size=${size}`,{signal:controller.signal})
      if(!response.ok)throw new Error(response.status===409?'スナップショットを再読込してください':response.status===400?'範囲が不正です':'取得できません')
      const data=await response.json()
      if(controller.signal.aborted||asked!==currentSnapshot())return
      if(!acceptViewerResponse(data,asked,artifact,profileId??snapshot.profileId).ok)throw new Error('版が一致しない応答を破棄しました')
      const pinned=st.pinned.get(artifact)
      if(pinned&&pinned!==data.version){showToolbar('stale',data);status.textContent='ファイルの版が変わりました。再読込してください';st.pinned.delete(artifact);return}
      st.pinned.set(artifact,data.version)
      st.data=data;dialog.dataset.cvStale='false';dialog.dataset.cvVersion=data.version;dialog.dataset.cvKind=data.kind;dialog.dataset.cvMode=st.mode
      dialog.dataset.cvFirst=String(data.window.first);dialog.dataset.cvLast=String(data.window.last);dialog.dataset.cvTotal=String(data.totalLines)
      if(pendingAnchor){
        st.selectedAnchor=pendingAnchor.id;st.cursor={line:pendingAnchor.line,column:pendingAnchor.column}
        pendingAnchor=null
      }
      showToolbar('ready',data);paint();showLocation()
      if(pendingReveal&&st.cursor){
        body.querySelector(`[data-line="${st.cursor.line}"]`)?.scrollIntoView({block:'nearest'})
        pendingReveal=false
      }
      status.textContent=st.mode==='focus'
        ?`集中: ${data.file} L${data.window.first}-${data.window.last} (原ファイル ${data.totalLines} 行の範囲参照・編集不可)`
        :`全文: ${data.file} L${data.window.first}-${data.window.last} / ${data.totalLines} 行 (read-only)`
      if(data.anchors==null)status.textContent+=` / アンカー・scope・level: ${UNKNOWN}`
      record({op:'load',artifact,mode:st.mode,first:data.window.first,last:data.window.last})
    }catch(error){
      if(error.name!=='AbortError'){status.textContent=error.message;showToolbar('error',st.data);body.replaceChildren()}
    }
  }
  select.onchange=()=>{pendingAnchor=null;pendingReveal=false;st.first=1;st.data=null;st.cursor=null;st.selectedAnchor=null;popupHost.hidden=true;load()}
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
  button.onclick=()=>{dialog.showModal();load()}
  return target=>{
    if(!list.some(f=>f.id===target?.artifactRef&&f.kind==='RTL')||!Number.isSafeInteger(target.line)||target.line<1)return false
    select.value=target.artifactRef;st.mode='full';focusBox.hidden=true
    st.first=Math.floor((target.line-1)/PAGE)*PAGE+1
    st.cursor={line:target.line,column:1};st.selectedAnchor=null;st.data=null;pendingReveal=true
    if(!dialog.open)dialog.showModal()
    load();return true
  }
}
