import {renderAdapterOverview,renderAdapterRow} from './eda-adapter.mjs'
import {setupStaReview} from './sta-review.js'
import {setupEdaImport} from './eda-import.js'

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
    '<details data-sta><summary>STA / CDC 原報告プレビュー</summary>'+
    '<p>登録済み報告の固定形式を読取専用で解析します。実行・承認は未確認です。</p>'+
    '<fieldset><legend>報告の条件</legend><label>報告 <select data-sta-file></select></label> '+
    '<label>形式 <select data-sta-format><option value="primetime-slack-subset">STA path slack</option><option value="cdc-rule-subset">CDC rule</option></select></label> '+
    '<label>ツール <input data-sta-tool maxlength="128"></label> <label>版 <input data-sta-version maxlength="128"></label> '+
    '<label>条件ダイジェスト <input data-sta-digest maxlength="64" placeholder="SHA-256"></label> '+
    '<label>時間単位 <select data-sta-unit><option value="">未指定</option><option>ns</option><option>ps</option><option>fs</option><option>us</option><option>ms</option><option>s</option></select></label> '+
    '<label>モード <input data-sta-mode maxlength="128"></label> <label>コーナー <input data-sta-corner maxlength="128"></label> '+
    '<button data-sta-open>プレビュー</button></fieldset><p data-sta-status role="status"></p><div data-sta-rows></div>'+
    '<nav><button data-sta-prev>前へ</button><button data-sta-next>次へ</button></nav>'+
    '<section data-sta-review hidden></section></details>'+
    '<details><summary>EDA 候補の照合・公開</summary><section data-eda-import></section></details>'+
    '<details data-diagnostics><summary>EDA 診断 / SARIF</summary><select data-category aria-label="診断分類">'+
    '<option value="">全分類</option><option>lint</option><option>cdc</option><option>rdc</option>'+
    '<option>sta</option><option>power</option><option>other</option></select>'+
    '<p data-diag-status role="status"></p><div data-diag-rows></div>'+
    '<nav><button data-diag-prev>前へ</button><button data-diag-next>次へ</button></nav></details>'
  document.body.append(dialog)
  const overview=document.createElement('div')
  dialog.querySelector('[data-rows]').before(overview)
  const $=key=>dialog.querySelector('[data-'+key+']')
  let offset=0,next=null,ticket=0,sdcTicket=0,sdcOffset=0,sdcNext=null,sdcTimer=null
  let diagTicket=0,diagOffset=0,diagNext=null
  let staTicket=0,staOffset=0,staNext=null
  const staReview=setupStaReview($('sta-review'),snapshot,requirement)
  setupEdaImport($('eda-import'),snapshot)
  function node(tag,text){const n=document.createElement(tag);n.textContent=text;return n}
  for(const file of files.filter(f=>['log','other'].includes(f.artifactKind))){
    const option=node('option',file.path);option.value=file.id;$('sta-file').append(option)
  }
  $('sta-open').disabled=!$('sta-file').value
  async function loadSta(start=0,newSearch=false){
    if(newSearch)staReview.reset()
    const t=++staTicket;staOffset=start
    const params=new URLSearchParams({format:$('sta-format').value,tool:$('sta-tool').value.trim(),
      toolVersion:$('sta-version').value.trim(),conditionsDigest:$('sta-digest').value.trim(),offset:String(start)})
    for(const [key,field] of [['timeUnit','unit'],['mode','mode'],['corner','corner']]){
      const value=$('sta-'+field).value.trim();if(value)params.set(key,value)
    }
    $('sta-status').textContent='解析中…';$('sta-rows').replaceChildren()
    $('sta-prev').disabled=true;$('sta-next').disabled=true;staNext=null
    try{
      const response=await fetch('/api/v1/sta-cdc-preview/'+snapshot.snapshotId+'/'+$('sta-file').value+'?'+params,
        {headers:{'X-SAEL-Session':snapshot.session||''}})
      if(!response.ok)throw Error('報告を取得できません。条件と原文の版を確認してください。')
      const data=await response.json();if(t!==staTicket||!dialog.open)return
      if(newSearch)staReview.reset(data.metadata,data.artifactId)
      staNext=data.nextOffset
      $('sta-status').textContent=data.total+' 件 · '+data.status+' · 未解析行 '+data.unsupportedLineCount+' 件 · 実行未確認'
      $('sta-prev').disabled=!start;$('sta-next').disabled=staNext===null
      for(const row of data.items){
        const card=node('article','')
        card.append(node('strong','L'+row.startLine+'–'+row.endLine+' · '+(row.complete?'項目あり':'不足項目あり')))
        const fields=Object.entries(row.fieldLines).filter(([key])=>!key.startsWith('waiver'))
          .map(([key,line])=>key+' '+(row[key]??'')+' (L'+line+')')
        if(row.waiver){
          const w=row.waiver
          fields.push('waiver '+[w.state,w.id,w.reason,w.reviewer,w.expires].filter(Boolean).join(' · '))
        }
        card.append(node('p',fields.join(' · ')))
        if(row.missingFields.length)card.append(node('p','不足 '+row.missingFields.join(' · ')))
        const source=node('button','報告原文 L'+row.startLine),quote=node('pre')
        source.onclick=async()=>{
          try{
            const response=await fetch('/api/lines/'+data.artifactId+'/'+data.metadata.sha256+'/'+row.startLine,
              {headers:{'X-SAEL-Session':snapshot.session||''}})
            if(!response.ok)throw Error()
            quote.textContent=(await response.json())[0]||''
          }catch{quote.textContent='原文を取得できません。'}
        }
        card.append(source,quote);staReview.add(card,row);$('sta-rows').append(card)
      }
    }catch(e){if(t===staTicket)$('sta-status').textContent=e.message}
  }
  $('sta-open').onclick=()=>loadSta(0,true)
  for(const field of dialog.querySelector('[data-sta] fieldset').querySelectorAll('input,select')){
    field.oninput=()=>{staTicket++;staReview.reset();$('sta-rows').replaceChildren();$('sta-status').textContent='条件を変更しました。再プレビューしてください。';staNext=null;$('sta-prev').disabled=true;$('sta-next').disabled=true}
  }
  $('sta-prev').onclick=()=>loadSta(Math.max(0,staOffset-100))
  $('sta-next').onclick=()=>{if(staNext!==null)loadSta(staNext)}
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
    $('status').textContent='比較中…';$('rows').replaceChildren();overview.replaceChildren()
    try{
      const response=await fetch('/api/v1/eda/'+snapshot.snapshotId+'?'+params,
        {headers:{'X-SAEL-Session':snapshot.session||''}})
      if(!response.ok)throw Error('EDA比較を取得できません。')
      const data=await response.json()
      if(t!==ticket)return
      next=data.nextOffset
      $('status').textContent=data.items.length+' 件 · profile '+snapshot.profileId
      $('prev').disabled=!start;$('next').disabled=next===null
      overview.replaceChildren(renderAdapterOverview(data.adapterView))
      const readSource=async m=>{
        const response=await fetch('/api/lines/'+m.artifactId+'/'+m.contentHash+'/'+m.sourceLine,
          {headers:{'X-SAEL-Session':snapshot.session||''}})
        if(!response.ok)throw Error()
        const lines=await response.json()
        return lines[0]||''
      }
      for(const row of data.items)$('rows').append(renderAdapterRow(row,readSource))
    }catch(e){if(t===ticket)$('status').textContent=e.message}
  }
  button.onclick=()=>{$('req').value=requirement()||'';dialog.showModal();load()}
  $('close').onclick=()=>dialog.close()
  dialog.onclose=()=>{ticket++;sdcTicket++;diagTicket++;staTicket++;clearTimeout(sdcTimer)}
  dialog.querySelector('form').onsubmit=e=>{e.preventDefault();load()}
  $('prev').onclick=()=>load(Math.max(0,offset-100))
  $('next').onclick=()=>{if(next!==null)load(next)}
}
