// Candidate search only. Textual similarity never establishes a signal mapping.
const KEYWORDS=new Set(('assign always always_ff always_comb always_latch begin end if else case endcase default '+
  'posedge negedge logic wire reg input output inout module endmodule or and not parameter localparam '+
  'signed unsigned for generate endgenerate typedef struct packed int integer bit function endfunction').split(' '))

// Source coordinates are half-open. Navigate bounded windows without
// materializing every line of a potentially large RTL anchor.
export function candidateSourceWindow(anchors,position={index:0,line:null}){
  const index=position.index,span=anchors[index]?.span
  if(!span||!Number.isSafeInteger(span.startLine)||!Number.isSafeInteger(span.endLine))return null
  const last=span.endLine-(span.endColumn===1&&span.endLine>span.startLine?1:0)
  const line=position.line??span.startLine
  if(line<span.startLine||line>last)return null
  const final=span.endLine<line+8||(span.endLine===line+8&&span.endColumn===1)
  const end=final?span.endLine:line+8
  const window={...anchors[index],span:{startLine:line,startColumn:line===span.startLine?span.startColumn:1,
    endLine:end,endColumn:final?span.endColumn:1}}
  const next=final?(index+1<anchors.length?{index:index+1,line:null}:null):{index,line:end}
  let previous=null
  if(line>span.startLine)previous={index,line:Math.max(span.startLine,line-8)}
  else if(index>0){
    const prev=anchors[index-1]?.span
    if(prev){
      const prevLast=prev.endLine-(prev.endColumn===1&&prev.endLine>prev.startLine?1:0)
      previous={index:index-1,line:prev.startLine+Math.floor((prevLast-prev.startLine)/8)*8}
    }
  }
  return {anchor:window,previous,next}
}

export function candidateIdentifiers(text){
  // Remove comments and strings before collecting identifiers. This is a lexical hint only.
  const clean=String(text||'').replace(/\/\*[\s\S]*?\*\/|\/\/[^\n]*|"(?:\\.|[^"\\])*"|\b\d+'[sS]?[bBoOdDhH][0-9a-fA-F_xXzZ?]+/g,' ')
  const words=clean.match(/[A-Za-z_][A-Za-z0-9_$]*/g)||[]
  return [...new Set(words.filter(w=>w.length<=128&&!KEYWORDS.has(w)))].slice(0,24)
}

// Keep offsets intact while masking comments and strings. Locations refer to
// the actual source text, and remain candidates until a user verifies scope.
export function identifierLocations(text,span,{offset:skip=0,limit=256}={}){
  const source=String(text||'')
  const clean=source.replace(/\/\*[\s\S]*?\*\/|\/\/[^\n]*|"(?:\\.|[^"\\])*"|\b\d+'[sS]?[bBoOdDhH][0-9a-fA-F_xXzZ?]+/g,
    match=>match.replace(/[^\n]/g,' '))
  const result=[]
  let offset=0,ordinal=0,line=span.startLine,column=span.startColumn
  function advance(to){
    // Source coordinates count code points, while RegExp offsets are UTF-16.
    // Walk each source character once, including masked comments and strings.
    while(offset<to){
      const point=source.codePointAt(offset)
      offset+=point>0xffff?2:1
      if(point===10){line++;column=1}else column++
    }
  }
  for(const match of clean.matchAll(/[A-Za-z_][A-Za-z0-9_$]*/g)){
    const word=match[0]
    if(word.length>128||KEYWORDS.has(word))continue
    if(ordinal++<skip)continue
    advance(match.index)
    result.push({word,span:{startLine:line,startColumn:column,endLine:line,endColumn:column+word.length}})
    if(result.length>=limit)break
  }
  return result
}

export async function collectCandidateSources(anchors,files,read,signal,readBatch=null,locationPage={}){
  const byId=new Map(files.map(file=>[file.id,file])),seen=new Set()
  const tasks=anchors.slice(0,12).flatMap(a=>{
    const file=byId.get(a.artifactId), span=a.span
    if(!file||file.artifactKind!=='rtl'||!file.hash||!span)return []
    const end=Math.min(span.endLine,span.startLine+8)
    const path=[file.id,file.hash,span.startLine,span.startColumn,end,end===span.endLine?span.endColumn:1].join('/')
    if(seen.has(path))return []
    seen.add(path)
    return [{file,span,path,range:{startLine:span.startLine,startColumn:span.startColumn,
      endLine:end,endColumn:end===span.endLine?span.endColumn:1}}]
  })
  if(readBatch&&tasks.length){
    const items=await readBatch(tasks.map(({file,range})=>({artifact:file.id,hash:file.hash,span:range})),signal)
    if(signal.aborted)return []
    return items.flatMap(item=>{
      const task=tasks[item.index]
      if(!task||item.status!=='ok'||typeof item.text!=='string')return []
      const {file,span}=task
      return identifierLocations(item.text,span,locationPage).map(location=>({...location,artifact:file.id,hash:file.hash,path:file.path}))
    })
  }
  const rows=new Array(tasks.length)
  let next=0
  async function worker(){
    while(!signal.aborted&&next<tasks.length){
      const i=next++, {file,span,path}=tasks[i]
      try{
        const response=await read('/api/range/'+path,{signal})
        if(response.ok)rows[i]=identifierLocations((await response.json()).text,span,locationPage)
          .map(location=>({...location,artifact:file.id,hash:file.hash,path:file.path}))
      }catch(error){if(signal.aborted)return}
    }
  }
  await Promise.all(Array.from({length:Math.min(3,tasks.length)},worker))
  return signal.aborted?[]:rows.flatMap(row=>row||[])
}

// Bound concurrent reads while preserving source order. Cancellation stops new work.
export async function collectCandidateWords(anchors,files,read,signal){
  const byId=new Map(files.map(file=>[file.id,file]))
  const tasks=anchors.slice(0,12).flatMap(a=>{
    const file=byId.get(a.artifactId), span=a.span
    if(!file||file.artifactKind!=='rtl'||!file.hash||!span)return []
    const end=Math.min(span.endLine,span.startLine+8)
    return [[file.id,file.hash,span.startLine,span.startColumn,end,end===span.endLine?span.endColumn:1].join('/')]
  })
  const words=new Array(tasks.length)
  let next=0
  async function worker(){
    while(!signal.aborted&&next<tasks.length){
      const i=next++
      try{
        const response=await read('/api/range/'+tasks[i],{signal})
        if(response.ok)words[i]=candidateIdentifiers((await response.json()).text)
      }catch(error){if(signal.aborted)return}
    }
  }
  await Promise.all(Array.from({length:Math.min(3,tasks.length)},worker))
  return signal.aborted?[]:words.flatMap(w=>w||[])
}

export function mountDiagramWaveCandidates(host,{request,snapshot,files,anchors,openSignal,
  openSource=detail=>window.dispatchEvent(new CustomEvent('sael:source-jump',{detail}))}){
  const el=(tag,text)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;return n}
  const root=el('section'), title=el('strong','波形信号の候補'), status=el('p','RTL 原文を確認中…')
  status.setAttribute('role','status')
  const waves=el('select'), names=el('select'), search=el('button','候補を検索'), more=el('button','次の候補')
  const previousRange=el('button','前の RTL 範囲'),nextRange=el('button','次の RTL 範囲'),rangeLabel=el('span')
  previousRange.type=nextRange.type='button'
  const previousWords=el('button','前の識別子群'),nextWords=el('button','次の識別子群'),wordLabel=el('span')
  previousWords.type=nextWords.type='button'
  waves.setAttribute('aria-label','VCD ファイル');names.setAttribute('aria-label','RTL 識別子')
  for(const f of files.filter(f=>/\.vcd$/i.test(f.path)))waves.add(new Option(f.path,f.id))
  search.type=more.type='button';more.hidden=true;search.disabled=true;waves.disabled=names.disabled=true
  const list=el('div')
  const locations=el('select'), jump=el('button','選択識別子の RTL 原文へ')
  locations.setAttribute('aria-label','RTL 識別子の位置');jump.type='button';jump.disabled=true
  root.append(title,el('p','原文の識別子と VCD 名の一致は候補です。instance と bit 範囲を確認してください。'),
    previousRange,rangeLabel,nextRange,previousWords,wordLabel,nextWords,waves,names,search,more,status,list,locations,jump);host.append(root)
  let controller=null,timer=null,disposed=false,after=null,serial=0
  let sourceRows=[],position={index:0,line:null}
  const byId=new Map(files.map(f=>[f.id,f]))
  const sourceAnchors=anchors.filter(a=>byId.get(a.artifactId)?.artifactKind==='rtl'&&a.span)
  let rangePage=null,wordOffset=0
  previousRange.onclick=()=>{if(rangePage?.previous){position=rangePage.previous;identifiers()}}
  nextRange.onclick=()=>{if(rangePage?.next){position=rangePage.next;identifiers()}}
  previousWords.onclick=()=>identifiers(Math.max(0,wordOffset-256))
  nextWords.onclick=()=>identifiers(wordOffset+256)
  function updateLocations(){
    const matching=sourceRows.filter(row=>row.word===names.value)
    locations.replaceChildren(...matching.map((row,i)=>new Option(
      (row.path||row.artifact)+':'+row.span.startLine+':'+row.span.startColumn,String(i))))
    locations.disabled=!matching.length;jump.disabled=!matching.length
  }
  jump.onclick=()=>{
    const row=sourceRows.filter(row=>row.word===names.value)[Number(locations.value)]
    if(row)openSource({artifact:row.artifact,hash:row.hash,span:row.span,search:true})
  }
  const headers={'X-SAEL-Session':snapshot.session||''}
  function begin(){controller?.abort();clearTimeout(timer);controller=new AbortController();serial++;return controller.signal}
  async function identifiers(offset=0){
    const signal=begin()
    wordOffset=offset;previousWords.disabled=nextWords.disabled=true
    wordLabel.textContent='識別子 '+(offset+1)+'–'+(offset+256)
    rangePage=candidateSourceWindow(sourceAnchors,position)
    previousRange.disabled=!rangePage?.previous;nextRange.disabled=!rangePage?.next
    rangeLabel.textContent=rangePage?rangePage.anchor.artifactId+' · L'+rangePage.anchor.span.startLine+
      '–'+rangePage.anchor.span.endLine:'RTL 範囲なし'
    sourceRows=[];names.replaceChildren();list.replaceChildren();locations.replaceChildren()
    search.disabled=true;names.disabled=waves.disabled=true;more.hidden=true;after=null
    if(!rangePage){status.textContent='登録済み RTL 範囲がありません。';return}
    let rows
    try{
      rows=await collectCandidateSources([rangePage.anchor],files,(path,options)=>request(path,{...options,headers}),signal,
        async(ranges,signal)=>{
          const response=await request('/api/v1/source-range-batch',{method:'POST',signal,
            headers:{...headers,'Content-Type':'application/json','X-SAEL-Confirm':'yes'},
            body:JSON.stringify({snapshotId:snapshot.snapshotId,ranges})})
          if(!response.ok)throw Error('RTL 原文の版または範囲を確認してください。')
          const data=await response.json()
          if(data.snapshotId!==snapshot.snapshotId||!Array.isArray(data.items))throw Error('RTL 原文の版が一致しません。')
          return data.items
        },{offset,limit:257})
    }catch(error){if(!signal.aborted)status.textContent=error.message;return}
    if(signal.aborted||disposed)return
    const hasMore=rows.length>256
    sourceRows=rows.slice(0,256)
    previousWords.disabled=offset===0;nextWords.disabled=!hasMore
    wordLabel.textContent='識別子 '+(sourceRows.length?offset+1:0)+'–'+(offset+sourceRows.length)
    const words=sourceRows.map(row=>row.word)
    names.replaceChildren(...[...new Set(words)].map(w=>new Option(w,w)))
    status.textContent=!waves.value?'登録済み VCD がありません。':!names.value?'RTL 識別子を取得できません。':
      '識別子を選択して検索してください。'
    waves.disabled=!waves.options.length;names.disabled=!names.options.length
    search.disabled=!waves.value||!names.value
    updateLocations()
  }
  async function load(offset=null,signal=begin()){
    const word=names.value, file=waves.value
    if(!word||!file)return
    if(offset===null){list.replaceChildren();after=null}
    more.hidden=true;status.textContent='VCD 索引を検索中…'
    try{
      const q=new URLSearchParams({search:word,...(offset===null?{}:{after:String(offset)})})
      const response=await request('/api/v1/waveform/'+snapshot.snapshotId+'/'+file+'?'+q,{signal,headers})
      if(!response.ok)throw Error('波形候補を取得できません。')
      const data=await response.json();if(signal.aborted||disposed)return
      if(data.state==='running'||data.state==='busy'){
        status.textContent='VCD 索引を準備中…';timer=setTimeout(()=>load(offset,signal),1000);return
      }
      if(data.state!=='ready')throw Error('VCD 索引を利用できません。')
      const exact=data.signals.filter(s=>s.name.split('.').at(-1).replace(/\[-?\d+(?::-?\d+)?\]$/,'')===word)
      for(const s of exact){
        const b=el('button',s.name+' ['+s.width+'] → 波形を開く');b.type='button'
        b.onclick=()=>{
          const candidate=sourceRows.filter(row=>row.word===names.value)[Number(locations.value)]
          openSignal?.({artifactId:file,signalId:s.id,name:s.name,
            sourceCandidate:candidate?{artifact:candidate.artifact,hash:candidate.hash,span:candidate.span,
              word:candidate.word}:null})
        };list.append(b)
      }
      after=data.nextAfter;more.hidden=after==null
      status.textContent='名前一致の候補を表示中 · '+(exact.length?'選択して確認':'このページに一致なし')
    }catch(error){if(!signal.aborted)status.textContent=error.message}
  }
  search.onclick=()=>load()
  more.onclick=()=>{if(after!=null)load(after,begin())}
  waves.onchange=names.onchange=()=>{begin();updateLocations();list.replaceChildren();more.hidden=true;after=null;status.textContent='候補を検索してください。'}
  identifiers()
  return {dispose(){disposed=true;controller?.abort();clearTimeout(timer);root.remove()}}
}
