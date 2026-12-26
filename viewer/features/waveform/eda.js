export function setupEda(snapshot,requirement,files,trigger=null){
  const button=trigger||document.createElement('button');button.textContent='EDA 制約'
  if(!trigger)document.getElementById('evidence-commands').append(button)
  const dialog=document.createElement('dialog');dialog.className='eda-dialog'
  dialog.setAttribute('aria-label','EDA 制約比較')
  dialog.innerHTML='<header><strong>EDA 制約比較</strong><button data-close>閉じる</button></header>'+
    '<form><label>要求 ID <input data-req placeholder="空欄で全要求"></label><button>表示</button></form>'+
    '<p data-status role="status"></p><p>ツールの比較結果は要求全体の合格を示しません。</p><div data-rows></div>'+
    '<nav><button data-prev>前へ</button><button data-next>次へ</button></nav>'+
    '<details><summary>SDC 制約一覧</summary><select data-sdc aria-label="SDC ファイル"></select>'+
    '<button data-sdc-open>静的解析</button><p data-sdc-status role="status"></p><div data-sdc-rows></div>'+
    '<nav><button data-sdc-prev>前へ</button><button data-sdc-next>次へ</button></nav></details>'+
    '<details data-diagnostics><summary>EDA 診断 / SARIF</summary><select data-category aria-label="診断分類">'+
    '<option value="">全分類</option><option>lint</option><option>cdc</option><option>rdc</option>'+
    '<option>sta</option><option>power</option><option>other</option></select>'+
    '<p data-diag-status role="status"></p><div data-diag-rows></div>'+
    '<nav><button data-diag-prev>前へ</button><button data-diag-next>次へ</button></nav></details>'
  document.body.append(dialog)
  const $=key=>dialog.querySelector('[data-'+key+']')
  let offset=0,next=null,ticket=0,sdcTicket=0,sdcOffset=0,sdcNext=null,sdcTimer=null
  let diagTicket=0,diagOffset=0,diagNext=null
  function node(tag,text){const n=document.createElement(tag);n.textContent=text;return n}
  async function loadDiagnostics(start=0){
    const t=++diagTicket;diagOffset=start
    const params=new URLSearchParams({offset:String(start)})
    if($('category').value)params.set('category',$('category').value)
    $('diag-status').textContent='取得中…';$('diag-rows').replaceChildren()
    try{
      const response=await fetch('/api/v1/eda-diagnostics/'+snapshot.snapshotId+'?'+params,
        {headers:{'X-SAEL-Session':snapshot.session||''}})
      if(!response.ok)throw Error('診断を取得できません。')
      const data=await response.json()
      if(t!==diagTicket)return
      diagNext=data.nextOffset
      $('diag-status').textContent=data.total+' 件 · 抑制情報を含む'
      $('diag-prev').disabled=!start;$('diag-next').disabled=diagNext===null
      for(const row of data.items){
        const card=node('article','')
        card.append(node('strong',row.category+' · '+(row.ruleId||'規則IDなし')+' · '+row.level+' · '+(row.resultKind||'unknown')),
          node('p',row.message),node('small',row.runId+' · '+row.runState+' · '+row.artifactId+' '+row.reportPointer))
        if(row.suppressionPresent)card.append(node('p','抑制情報あり。原報告を確認してください。'))
        if(row.locationCount>1)card.append(node('small','位置 '+row.locationCount+' 件 · 先頭位置を表示'))
        if(row.location&&['rtl','sva','checker','test','uvm'].includes(row.targetKind)&&row.runState==='current'){
          const b=node('button',row.location.artifactId+' L'+row.location.line+' → 原文')
          b.onclick=()=>{dialog.close();const l=row.location.line
            window.dispatchEvent(new CustomEvent('sael:source-jump',{detail:{artifact:row.location.artifactId,
              span:{startLine:l,endLine:l,startColumn:1,endColumn:2}}}))}
          card.append(b)
        }else if(row.unresolvedLocation)card.append(node('small','未解決: '+row.unresolvedLocation))
        $('diag-rows').append(card)
      }
    }catch(e){if(t===diagTicket)$('diag-status').textContent=e.message}
  }
  $('diagnostics').ontoggle=()=>{if($('diagnostics').open)loadDiagnostics()}
  $('category').onchange=()=>loadDiagnostics()
  $('diag-prev').onclick=()=>loadDiagnostics(Math.max(0,diagOffset-100))
  $('diag-next').onclick=()=>{if(diagNext!==null)loadDiagnostics(diagNext)}
  for(const file of files.filter(f=>/\.sdc$/i.test(f.path))){
    const option=node('option',file.path);option.value=file.id;$('sdc').append(option)
  }
  $('sdc-open').disabled=!$('sdc').value
  async function loadSdc(start=0,retry=false){
    if(!$('sdc').value)return
    clearTimeout(sdcTimer)
    const t=++sdcTicket;sdcOffset=start
    $('sdc-status').textContent='静的解析中…';$('sdc-rows').replaceChildren()
    try{
      const params=new URLSearchParams({offset:String(start)})
      if(retry)params.set('retry','1')
      const response=await fetch('/api/v1/sdc/'+snapshot.snapshotId+'/'+$('sdc').value+'?'+params,
        {headers:{'X-SAEL-Session':snapshot.session||''}})
      if(!response.ok)throw Error('SDCを取得できません。')
      const data=await response.json()
      if(t!==sdcTicket||!dialog.open)return
      if(data.state==='running'||data.state==='busy'){
        sdcTimer=setTimeout(()=>loadSdc(start),1000);return
      }
      if(data.state!=='ready')throw Error(data.message||'SDC解析に失敗しました。')
      sdcNext=data.nextOffset
      $('sdc-status').textContent=data.total+' 件 · '+(data.stale?'原文変更後 · ':'')+'対象は構文上の候補です。'
      $('sdc-prev').disabled=!start;$('sdc-next').disabled=sdcNext===null
      for(const row of data.items){
        const card=node('article','')
        card.append(node('strong',row.command+' · L'+row.firstLine+'–'+row.lastLine+' · '+row.status),
          node('pre',row.text+(row.truncated?' …':'')))
        if(row.selectors.length)card.append(node('small',row.selectors.map(s=>s.kind+' '+s.expression).join(' · ')))
        $('sdc-rows').append(card)
      }
    }catch(e){if(t===sdcTicket)$('sdc-status').textContent=e.message+' 再度「静的解析」を押してください。'}
  }
  $('sdc-open').onclick=()=>loadSdc(0,true)
  $('sdc').onchange=()=>{sdcTicket++;clearTimeout(sdcTimer);$('sdc-rows').replaceChildren();$('sdc-status').textContent=''}
  $('sdc-prev').onclick=()=>loadSdc(Math.max(0,sdcOffset-100))
  $('sdc-next').onclick=()=>{if(sdcNext!==null)loadSdc(sdcNext)}
  async function load(start=0){
    const t=++ticket;offset=start
    const params=new URLSearchParams({offset:String(start)})
    if($('req').value.trim())params.set('requirement',$('req').value.trim())
    $('status').textContent='比較中…';$('rows').replaceChildren()
    try{
      const response=await fetch('/api/v1/eda/'+snapshot.snapshotId+'?'+params,
        {headers:{'X-SAEL-Session':snapshot.session||''}})
      if(!response.ok)throw Error('EDA比較を取得できません。')
      const data=await response.json()
      if(t!==ticket)return
      next=data.nextOffset
      $('status').textContent=data.items.length+' 件 · profile '+snapshot.profileId
      $('prev').disabled=!start;$('next').disabled=next===null
      for(const row of data.items){
        const c=row.constraint,m=row.measurement
        const card=node('article','')
        card.append(node('strong',row.requirementId+' · '+c.id+' · '+row.status),
          node('p',c.metric+' '+c.operator+' '+c.value+' '+c.unit),
          node('small',[c.scope,c.mode,c.corner,c.domain].join(' · ')))
        if(m){
          const tool=row.provenance?.tool
          if(tool)card.append(node('small','ツール '+tool.name+' · '+tool.version+' · '+(row.provenance.capability||'unknown')))
          card.append(node('p',m.value+' '+m.unit+' · '+m.method+' · '+row.runId+' · '+row.runState),
            node('small',[m.scope,m.mode,m.corner,m.domain].join(' · ')))
          if(row.value!==undefined)card.append(node('p','換算値 '+row.value+' '+row.unit+' · 元単位 '+m.unit))
          if(row.margin!==undefined)card.append(node('p','余裕 '+row.margin+' '+row.unit))
          if(row.reasons?.length)card.append(node('p','条件不一致 '+row.reasons.join(', ')))
          const source=node('button','報告原文 L'+m.sourceLine),quote=node('pre','')
          source.onclick=async()=>{
            try{
              const response=await fetch('/api/lines/'+m.artifactId+'/'+m.contentHash+'/'+m.sourceLine)
              if(!response.ok)throw Error()
              const lines=await response.json();quote.textContent=lines[0]||''
            }catch{quote.textContent='原文を取得できません。'}
          }
          card.append(source,quote)
        }
        $('rows').append(card)
      }
    }catch(e){if(t===ticket)$('status').textContent=e.message}
  }
  button.onclick=()=>{$('req').value=requirement()||'';dialog.showModal();load()}
  $('close').onclick=()=>dialog.close()
  dialog.onclose=()=>{ticket++;sdcTicket++;diagTicket++;clearTimeout(sdcTimer)}
  dialog.querySelector('form').onsubmit=e=>{e.preventDefault();load()}
  $('prev').onclick=()=>load(Math.max(0,offset-100))
  $('next').onclick=()=>{if(next!==null)load(next)}
}
