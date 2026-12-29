// This report measures sampled antecedents, without implying proof or a
// functional-coverage percentage. Accept only bounded, nonnegative counters.
export function antecedentReport(value){
  if(value?.metric!=='posedge_antecedent_hits'||!value.counts||Array.isArray(value.counts)||
    typeof value.counts!=='object')return null
  const entries=Object.entries(value.counts)
  if(!entries.length||entries.length>1000||entries.some(([name,count])=>
    !/^a_[a-zA-Z0-9_]{1,120}$/.test(name)||!Number.isSafeInteger(count)||count<0))return null
  return entries.map(([name,count])=>({name,count})).sort((a,b)=>a.name.localeCompare(b.name))
}

export function matchingAssertions(items,name){
  return items.filter(item=>item.kind==='assert'&&item.name===name&&
    Number.isInteger(item.span?.startLine)&&Number.isInteger(item.span?.endLine))
}

export function antecedentSources(files){
  return files.filter(f=>f.artifactKind==='coverage'&&/\.json$/i.test(f.path)&&
    Number.isInteger(f.lines)&&f.lines>0&&f.lines<=2000)
}

export async function readAntecedents(file,request,signal){
  let text='', first=1
  while(first<=file.lines){
    const response=await request('/api/lines/'+file.id+'/'+file.hash+'/'+first,{signal:signal})
    if(!response.ok)throw Error('レポートの版を確認してください。')
    const page=await response.json()
    if(!Array.isArray(page)||!page.length||page.some(line=>typeof line!=='string'))throw Error('レポートを読み取れません。')
    text+=page.join('\n')+'\n';first+=page.length
    if(text.length>131072)throw Error('レポートが大きすぎます。')
  }
  const parsed=antecedentReport(JSON.parse(text))
  if(!parsed)throw Error('対応する前件カバレッジ形式ではありません。')
  return parsed
}

export function setupAntecedentCoverage(files,snapshot){
  const sources=antecedentSources(files)
  if(!sources.length)return
  const button=document.createElement('button');button.textContent='前件カバレッジ';button.dataset.coverageOpen=''
  document.querySelector('header').append(button)
  const dialog=document.createElement('dialog');dialog.className='uvm-dialog'
  dialog.setAttribute('aria-label','SVA 前件カバレッジ')
  dialog.innerHTML='<header><strong>SVA 前件カバレッジ</strong><button data-close>閉じる</button></header>'+
    '<p>前件のサンプリング回数です。証明結果や機能カバレッジ率を示しません。</p>'+
    '<label>レポート <select data-file></select></label><label><input data-zero type="checkbox">未ヒットのみ</label>'+
    '<label>照合する SVA 原文 <select data-sva></select></label>'+
    '<p data-status role="status"></p><div data-rows></div>'
  document.body.append(dialog)
  const el=k=>dialog.querySelector('[data-'+k+']')
  for(const f of sources){const opt=document.createElement('option');opt.value=f.id;opt.textContent=f.path;el('file').append(opt)}
  const svaFiles=files.filter(f=>f.artifactKind==='sva'&&/\.svh?$/i.test(f.path))
  const placeholder=document.createElement('option');placeholder.value='';placeholder.textContent='選択してください';el('sva').append(placeholder)
  for(const f of svaFiles){const opt=document.createElement('option');opt.value=f.id;opt.textContent=f.path;el('sva').append(opt)}
  let controller=null, lookup=null, rows=[]
  function cancelLookup(){lookup?.abort();lookup=null}
  async function findAssertion(name,target){
    cancelLookup();const owner=lookup=new AbortController(), file=el('sva').value
    target.textContent='同名の assert を検索中…'
    try{
      let offset=0, attempts=0, found=[], diagnostics=false
      do{
        const params=new URLSearchParams({search:name,offset:String(offset)})
        const response=await fetch('/api/v1/sva/'+snapshot.snapshotId+'/'+file+'?'+params,
          {signal:owner.signal,headers:{'X-SAEL-Session':snapshot.session||''}})
        if(!response.ok)throw Error('SVA を取得できません。')
        const data=await response.json()
        if(data.state==='running'||data.state==='busy'){
          if(++attempts>60)throw Error('SVA 解析が完了していません。')
          await new Promise(resolve=>setTimeout(resolve,1000));continue
        }
        if(data.state!=='ready')throw Error(data.message||'SVA 解析に失敗しました。')
        diagnostics=diagnostics||data.stale||data.conditional||data.unexpandedMacros||data.parseDiagnostics
        found.push(...matchingAssertions(data.items,name))
        if(data.nextOffset!==null&&(!Number.isInteger(data.nextOffset)||data.nextOffset<=offset||offset>=500))
          throw Error('候補が多いため SVA 構造から確認してください。')
        offset=data.nextOffset
      }while(offset!==null&&!owner.signal.aborted)
      if(owner.signal.aborted)return
      target.textContent=found.length?'同名候補 '+found.length+' 件'+(diagnostics?' · 構文診断あり':''):'同名の assert は見つかりません。'
      for(const row of found){
        const jump=document.createElement('button');jump.textContent=row.scope+' · L'+row.span.startLine
        jump.onclick=()=>{dialog.close();window.dispatchEvent(new CustomEvent('sael:source-jump',
          {detail:{artifact:file,span:row.span}}))};target.append(jump)
      }
    }catch(error){if(!owner.signal.aborted)target.textContent=error.message}
  }
  function paint(){
    cancelLookup()
    const visible=rows.filter(r=>!el('zero').checked||r.count===0)
    el('rows').replaceChildren()
    for(const row of visible){
      const item=document.createElement('article')
      item.textContent=row.name+' · '+row.count+' hits'+(row.count===0?' · 未ヒット':'')
      if(el('sva').value){
        const button=document.createElement('button'), target=document.createElement('div')
        button.textContent='同名 assert を探す';button.onclick=()=>findAssertion(row.name,target)
        item.append(button,target)
      }
      el('rows').append(item)
    }
    el('status').textContent=rows.length+' 前件 · 未ヒット '+rows.filter(r=>r.count===0).length+' · 表示 '+visible.length
  }
  async function load(){
    cancelLookup();controller?.abort();const owner=controller=new AbortController()
    rows=[];el('rows').replaceChildren();el('status').textContent='レポート取得中…'
    const file=sources.find(f=>f.id===el('file').value)
    try{
      const parsed=await readAntecedents(file,fetch,owner.signal)
      if(owner.signal.aborted)return
      rows=parsed;paint()
    }catch(error){if(!owner.signal.aborted)el('status').textContent=error.message}
  }
  button.onclick=()=>{dialog.showModal();load()}
  el('file').onchange=load;el('zero').onchange=()=>{if(rows.length)paint()}
  el('sva').onchange=()=>{cancelLookup();if(rows.length)paint()}
  el('close').onclick=()=>dialog.close();dialog.onclose=()=>{controller?.abort();cancelLookup()}
}
