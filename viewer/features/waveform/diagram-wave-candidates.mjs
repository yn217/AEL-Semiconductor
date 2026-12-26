// Candidate search only. Textual similarity never establishes a signal mapping.
const KEYWORDS=new Set(('assign always always_ff always_comb always_latch begin end if else case endcase default '+
  'posedge negedge logic wire reg input output inout module endmodule or and not parameter localparam '+
  'signed unsigned for generate endgenerate typedef struct packed int integer bit function endfunction').split(' '))

export function candidateIdentifiers(text){
  // Remove comments and strings before collecting identifiers. This is a lexical hint only.
  const clean=String(text||'').replace(/\/\*[\s\S]*?\*\/|\/\/[^\n]*|"(?:\\.|[^"\\])*"|\b\d+'[sS]?[bBoOdDhH][0-9a-fA-F_xXzZ?]+/g,' ')
  const words=clean.match(/[A-Za-z_][A-Za-z0-9_$]*/g)||[]
  return [...new Set(words.filter(w=>w.length<=128&&!KEYWORDS.has(w)))].slice(0,24)
}

export function mountDiagramWaveCandidates(host,{request,snapshot,files,anchors,openSignal}){
  const el=(tag,text)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;return n}
  const root=el('section'), title=el('strong','波形信号の候補'), status=el('p','RTL 原文を確認中…')
  status.setAttribute('role','status')
  const waves=el('select'), names=el('select'), search=el('button','候補を検索'), more=el('button','次の候補')
  waves.setAttribute('aria-label','VCD ファイル');names.setAttribute('aria-label','RTL 識別子')
  for(const f of files.filter(f=>/\.vcd$/i.test(f.path)))waves.add(new Option(f.path,f.id))
  search.type=more.type='button';more.hidden=true;search.disabled=true;waves.disabled=names.disabled=true
  const list=el('div')
  root.append(title,el('p','原文の識別子と VCD 名の一致は候補です。instance と bit 範囲を確認してください。'),
    waves,names,search,more,status,list);host.append(root)
  let controller=null,timer=null,disposed=false,after=null,serial=0
  const headers={'X-SAEL-Session':snapshot.session||''}
  function begin(){controller?.abort();clearTimeout(timer);controller=new AbortController();serial++;return controller.signal}
  async function identifiers(){
    const signal=begin(), words=[]
    for(const a of anchors.slice(0,12)){
      if(signal.aborted)return
      const file=files.find(f=>f.id===a.artifactId)
      if(!file||file.artifactKind!=='rtl'||!file.hash)continue
      const s=a.span,end=Math.min(s.endLine,s.startLine+7)
      try{
        const path=[file.id,file.hash,s.startLine,s.startColumn,end,end===s.endLine?s.endColumn:1].join('/')
        const response=await request('/api/range/'+path,{signal,headers})
        if(response.ok)words.push(...candidateIdentifiers((await response.json()).text))
      }catch(error){if(signal.aborted)return}
    }
    if(signal.aborted||disposed)return
    names.replaceChildren(...[...new Set(words)].slice(0,24).map(w=>new Option(w,w)))
    status.textContent=!waves.value?'登録済み VCD がありません。':!names.value?'RTL 識別子を取得できません。':
      '識別子を選択して検索してください。'
    waves.disabled=!waves.options.length;names.disabled=!names.options.length
    search.disabled=!waves.value||!names.value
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
        b.onclick=()=>openSignal?.({artifactId:file,signalId:s.id,name:s.name});list.append(b)
      }
      after=data.nextAfter;more.hidden=after==null
      status.textContent='名前一致の候補を表示中 · '+(exact.length?'選択して確認':'このページに一致なし')
    }catch(error){if(!signal.aborted)status.textContent=error.message}
  }
  search.onclick=()=>load()
  more.onclick=()=>{if(after!=null)load(after,begin())}
  waves.onchange=names.onchange=()=>{begin();list.replaceChildren();more.hidden=true;after=null;status.textContent='候補を検索してください。'}
  identifiers()
  return {dispose(){disposed=true;controller?.abort();clearTimeout(timer);root.remove()}}
}
