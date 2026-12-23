// Shared read-only code viewer UI for RTL/UVM/SVA (docs/69 6.1). Renders the pure models of rtl-viewer.mjs.
// Unknown values (scope, level, anchors, definitions) are shown as 未判定, never as confirmed values.
import {codeToolbarModel,sourceLocationBarModel,stepAnchor,traceGutterModel,symbolPopupModel,focusRange,lineSegments,decorateLines,utf16Index} from './rtl-viewer.mjs'
const UNKNOWN='未判定'
const PAGE=192
const add=(doc,parent,tag,text,data={})=>{
  const el=doc.createElement(tag);el.textContent=text;Object.assign(el.dataset,data);parent.append(el);return el
}
const shown=v=>v==null?UNKNOWN:v

export function acceptViewerResponse(result,snapshot,artifact){
  if(!result||typeof result!=='object'||result.state!=='ready'||!Array.isArray(result.lines)||!result.window||result.readOnly!==true)return {ok:false,reason:'invalid'}
  if(result.snapshotId!==snapshot||result.artifact!==artifact)return {ok:false,reason:'version-mismatch'}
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

export function setupCodeViewer(button,{request,snapshot,files,currentSnapshot=()=>snapshot.snapshotId,profileId}){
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
  let active=null
  const anchors=()=>Array.isArray(st.data?.anchors)?st.data.anchors:[]
  const showLocation=()=>renderLocationBar(document,location,sourceLocationBarModel(st.cursor,anchors(),st.selectedAnchor))
  const showToolbar=(state,data=st.data)=>renderToolbar(document,toolbar,codeToolbarModel({
    kind:data?.kind,file:data?.file,version:data?.version,profile:data?.profileId??profileId,scope:data?.scope,level:data?.level,state}))
  const paint=()=>{
    const data=st.data
    body.replaceChildren()
    data.lines.forEach((text,i)=>{
      const line=data.window.first+i
      const row=add(document,body,'div','',{line:String(line)})
      const gutter=add(document,row,'span','',{gutter:''})
      renderGutterCell(document,gutter,Array.isArray(data.anchors)?traceGutterModel(data.anchors,line):null)
      add(document,row,'span',String(line),{lineNo:''})
      const code=add(document,row,'span',text,{code:''})
      const decorations=currentDecorations(data)
      if(decorations.length)renderDecoratedLine(document,row,code,text,line,decorations,gutter)
      const columnOf=()=>{
        const sel=window.getSelection?.()
        if(!sel||!sel.anchorNode||!code.contains(sel.anchorNode))return 1
        const range=document.createRange();range.selectNodeContents(code);range.setEnd(sel.anchorNode,sel.anchorOffset)
        return [...text.slice(0,range.toString().length)].length+1
      }
      code.onclick=()=>{
        const column=columnOf()
        st.cursor={line,column};showLocation();record({op:'cursor',line,column})
      }
      code.ondblclick=()=>{
        const column=columnOf()
        const word=wordAt(text,(utf16Index(text,column)??0)+1)
        st.cursor={line,column};showLocation()
        const popup=symbolPopupModel(word?{name:word,definitions:[],references:[]}:null,{level:data.level})
        renderSymbolPopup(document,popupHost,popup);record({op:'symbol',word,status:popup.status})
      }
    })
  }
  const load=async()=>{
    active?.abort()
    const controller=active=new AbortController(),asked=currentSnapshot(),artifact=select.value
    if(!artifact){status.textContent=`${UNKNOWN}: RTL/UVM/SVA ファイルがありません`;showToolbar('unknown',null);return}
    let first=st.first,size=PAGE
    if(st.mode==='focus'){
      const f=st.focus
      if(!f||f.diagnostic){status.textContent=`${UNKNOWN}: 範囲が不正です`;body.replaceChildren();return}
      first=f.startLine;size=Math.min(PAGE,f.endLine-f.startLine+1)
    }
    status.textContent='取得中…';showToolbar('loading',st.data);dialog.dataset.cvStale='true'
    try{
      const response=await request(`/api/code-viewer/${asked}/${artifact}?first=${first}&size=${size}`,{signal:controller.signal})
      if(!response.ok)throw new Error(response.status===409?'スナップショットを再読込してください':response.status===400?'範囲が不正です':'取得できません')
      const data=await response.json()
      if(controller.signal.aborted||asked!==currentSnapshot())return
      if(!acceptViewerResponse(data,asked,artifact).ok)throw new Error('版が一致しない応答を破棄しました')
      const pinned=st.pinned.get(artifact)
      if(pinned&&pinned!==data.version){showToolbar('stale',data);status.textContent='ファイルの版が変わりました。再読込してください';st.pinned.delete(artifact);return}
      st.pinned.set(artifact,data.version)
      st.data=data;dialog.dataset.cvStale='false';dialog.dataset.cvVersion=data.version;dialog.dataset.cvKind=data.kind;dialog.dataset.cvMode=st.mode
      dialog.dataset.cvFirst=String(data.window.first);dialog.dataset.cvLast=String(data.window.last);dialog.dataset.cvTotal=String(data.totalLines)
      showToolbar('ready',data);paint();showLocation()
      status.textContent=st.mode==='focus'
        ?`集中: ${data.file} L${data.window.first}-${data.window.last} (原ファイル ${data.totalLines} 行の範囲参照・編集不可)`
        :`全文: ${data.file} L${data.window.first}-${data.window.last} / ${data.totalLines} 行 (read-only)`
      if(data.anchors==null)status.textContent+=` / アンカー・scope・level: ${UNKNOWN}`
      record({op:'load',artifact,mode:st.mode,first:data.window.first,last:data.window.last})
    }catch(error){
      if(error.name!=='AbortError'){status.textContent=error.message;showToolbar('error',st.data);body.replaceChildren()}
    }
  }
  select.onchange=()=>{st.first=1;st.data=null;st.cursor=null;st.selectedAnchor=null;popupHost.hidden=true;load()}
  for(const b of dialog.querySelectorAll('[data-cv-mode]'))b.onclick=()=>{
    st.mode=b.dataset.cvMode;focusBox.hidden=st.mode!=='focus'
    if(st.mode==='full'){st.focus=null;load()}else status.textContent='集中する行範囲を指定してください'
  }
  q('[data-cv-apply]').onclick=()=>{
    const s=Number(q('[data-cv-start]').value),e=Number(q('[data-cv-end]').value)
    st.focus=focusRange(select.value,{startLine:s,endLine:e},st.data?.totalLines)
    record({op:'focus',...(st.focus.diagnostic?{diagnostic:st.focus.diagnostic}:{startLine:s,endLine:e})})
    load()
  }
  q('[data-cv-prev-page]').onclick=()=>{if(st.mode==='full'&&st.first>1){st.first=Math.max(1,st.first-PAGE);load()}}
  q('[data-cv-next-page]').onclick=()=>{
    if(st.mode==='full'&&st.data&&st.first+PAGE<=st.data.totalLines){st.first+=PAGE;load()}
  }
  for(const [sel,dir] of [['[data-cv-prev-anchor]',-1],['[data-cv-next-anchor]',1]])q(sel).onclick=()=>{
    const id=stepAnchor(anchors(),st.selectedAnchor,dir)
    if(id==null){status.textContent=`${UNKNOWN}: アンカーがありません`;return}
    st.selectedAnchor=id;showLocation();record({op:'anchor',id})
  }
  q('[data-close]').onclick=()=>dialog.close()
  button.onclick=()=>{dialog.showModal();load()}
}
