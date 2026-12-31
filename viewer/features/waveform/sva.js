import {panelModel,createSelection} from './sva-assertion.mjs'
import {request as fetch} from '../../services/connection.mjs'
const COMPONENT_KEYS={expression:'property'}

export function setupSva(files,snapshot,currentFile){
  const dialog=document.createElement('dialog');dialog.className='uvm-dialog'
  dialog.setAttribute('aria-label','SVA 構造')
  dialog.innerHTML='<header><strong>SVA 構造</strong><button data-close>閉じる</button></header>'+
    '<p>構文上の前件・後件・時点を表示します。実行結果や証明は別の証跡です。</p>'+
    '<div class="uvm-controls"><select data-file aria-label="SVA ファイル"></select>'+
    '<input data-search type="search" placeholder="名前・種類・スコープ" maxlength="256">'+
    '<label>設計単位内の行（任意） <input data-line type="number" min="1" step="1" placeholder="全体"></label>'+
    '<button data-current>関連範囲の位置</button>'+
    '<button data-apply>表示</button></div>'+
    '<p data-status role="status"></p><div data-rows></div>'+
    '<nav><button data-prev>前へ</button><button data-next>次へ</button></nav>'
  document.body.append(dialog)
  const $=k=>dialog.querySelector('[data-'+k+']')
  const node=(tag,text)=>{const n=document.createElement(tag);n.textContent=text;return n}
  const sources=files.filter(f=>['sva','checker','rtl','uvm','test'].includes(f.artifactKind)&&/\.svh?$/i.test(f.path))
  for(const f of sources){const opt=node('option',f.path);opt.value=f.id;$('file').append(opt)}
  let ticket=0,timer=null,debounce=null,offset=0,next=null,controller=null
  function jump(span,keepOpen){
    if(!span)return
    if(!keepOpen)dialog.close()
    window.dispatchEvent(new CustomEvent('sael:source-jump',{detail:{artifact:$('file').value,span}}))
  }
  async function load(start=0){
    controller?.abort();controller=new AbortController()
    clearTimeout(timer);const t=++ticket;offset=start
    if(!$('file').value){$('status').textContent='登録済みSVがありません。';return}
    $('status').textContent='構文を解析中…';$('rows').replaceChildren()
    $('prev').disabled=$('next').disabled=true
    try{
      const params=new URLSearchParams({offset:String(start),search:$('search').value})
      if($('line').value){
        if(!$('line').checkValidity())throw Error('有効な行番号を指定してください。')
        params.set('line',$('line').value)
      }
      const response=await fetch('/api/v1/sva/'+snapshot.snapshotId+'/'+$('file').value+'?'+params,
        {headers:{'X-SAEL-Session':snapshot.session||''},signal:controller.signal})
      if(!response.ok)throw Error('SVAを取得できません。')
      const data=await response.json()
      if(t!==ticket||!dialog.open)return
      if(data.state==='running'||data.state==='busy'){timer=setTimeout(()=>load(start),1000);return}
      if(data.state!=='ready')throw Error(data.message||'解析に失敗しました。')
      next=data.nextOffset
      $('status').textContent=data.total+' 件 · syntax_only'+(data.stale?' · 原文変更後':'')+
        (data.scope?' · '+data.scope.kind+' '+data.scope.name+' (L'+data.scope.startLine+'–'+data.scope.endLine+')':'')+
        (data.conditional?' · 条件付きコンパイル未評価':'')+
        (data.unexpandedMacros?' · 未展開マクロ '+data.unexpandedMacros:'')+
        (data.parseDiagnostics?' · 構文診断 '+data.parseDiagnostics:'')
      $('prev').disabled=!start;$('next').disabled=next===null
      for(const row of data.items){
        const card=node('article',''), c=row.components
        card.append(node('strong',row.kind+' '+(row.name||'')+' · L'+row.span.startLine),
          node('small',row.scope))
        const sel=createSelection({snapshotId:snapshot.snapshotId,profileId:snapshot.profileId??null})
        const model=panelModel(row,null)
        const panel=node('div','');panel.dataset.panel=''
        const expected=node('p',model.expected.text);expected.dataset.expectedTiming=model.expected.status
        const hasResults=!data.stale&&row.assertionResults?.length
        const measured=node('p',hasResults?'選択版の候補証跡（時系列波形なし）':model.measured.text+'（時系列波形なし）')
        measured.dataset.measured=model.measured.state
        panel.append(expected,measured)
        if(!data.stale){
          for(const comparison of row.semanticComparisons||[]){
            const line=node('p',`仕様候補 ${comparison.checkpointRef||comparison.instanceRef} · 構文照合 ${comparison.status} · 実行判定なし`)
            line.dataset.semanticComparison=comparison.status;panel.append(line)
            for(const check of comparison.checks||[]){
              const detail=node('p',`${check.field} · ${check.status} · 仕様 ${check.expected??'未指定/なし'} · 原文 ${check.observed??'未判定/なし'}`)
              detail.dataset.semanticField=check.field;detail.dataset.semanticStatus=check.status;panel.append(detail)
            }
            if(comparison.sourceAnchorRefs?.length)panel.append(node('small','仕様根拠 '+comparison.sourceAnchorRefs.join(', ')))
          }
          for(const result of row.assertionResults||[]){
            const line=node('p',`${result.instanceRef||'instance不明'} · ${result.kind} · ${result.status}`+
              ` · run ${result.runId||'未判定'} · tool規則 ${result.toolSemanticsRef||'未判定'}`+
              (result.reason?' · '+result.reason:''))
            line.dataset.assertionResult=result.status;panel.append(line)
            if(result.counts){
              const counts=node('small',Object.entries(result.counts).map(([key,value])=>
                `${key}: ${value??'未判定'}`).join(' · '))
              counts.dataset.attemptCounts='';panel.append(counts)
            }
          }
          for(const result of row.checkpointResults||[]){
            const line=node('p',`checkpoint ${result.checkpointId} · ${result.status} · 残義務 ${(result.remainingObligations||[]).join(', ')||'なし'}`)
            line.dataset.checkpointResult=result.status;panel.append(line)
          }
        }
        if(data.attemptImportError)panel.append(node('p',data.attemptImportError))
        const sync=(key,span,btn)=>{
          sel.selectComponent(row,key)
          card.querySelectorAll('button[aria-pressed]').forEach(x=>x.setAttribute('aria-pressed','false'))
          btn.setAttribute('aria-pressed','true');card.dataset.selected=key
          jump(span,true)
        }
        const whole=node('button','原文へ');whole.setAttribute('aria-pressed','false')
        whole.onclick=()=>sync('property',row.span,whole);card.append(whole)
        if(c.implication)card.append(node('p',c.implication==='|=>'?'非重複含意 |=>':'含意 '+c.implication))
        for(const key of ['clock','disable','antecedent','consequent','expression','target','instantiation']){
          if(!c[key])continue
          const b=node('button',key+' · '+c[key].text+(c[key].truncated?' …':''))
          b.setAttribute('aria-pressed','false')
          b.onclick=()=>sync(COMPONENT_KEYS[key]||key,c[key].span,b);card.append(b)
        }
        for(const temporal of c.temporal||[]){
          const b=node('button',temporal.kind+' · '+temporal.text+(temporal.truncated?' …':''))
          b.onclick=()=>jump(temporal.span);card.append(b)
        }
        if(row.reference){
          const ref=node('button',row.reference.name+' · '+row.reference.status)
          ref.disabled=!row.reference.span;ref.onclick=()=>jump(row.reference.span);card.append(ref)
        }
        card.append(panel)
        $('rows').append(card)
      }
    }catch(e){if(t===ticket)$('status').textContent=e.message}
  }
  document.getElementById('sva-structure').onclick=()=>{
    const current=currentFile()
    if(current&&sources.some(f=>f.id===current.art))$('file').value=current.art
    $('current').disabled=!current?.line||!sources.some(f=>f.id===current.art)
    $('line').value=''
    dialog.showModal();load()
  }
  $('close').onclick=()=>dialog.close()
  dialog.onclose=()=>{ticket++;controller?.abort();clearTimeout(timer);clearTimeout(debounce)}
  $('file').onchange=()=>{$('line').value='';load()}
  $('current').onclick=()=>{
    const current=currentFile()
    if(!current?.line||!sources.some(f=>f.id===current.art))return
    $('file').value=current.art;$('line').value=String(current.line);load()
  }
  $('apply').onclick=()=>load()
  $('line').onchange=()=>load()
  $('search').oninput=()=>{clearTimeout(debounce);debounce=setTimeout(()=>load(),200)}
  $('prev').onclick=()=>load(Math.max(0,offset-50))
  $('next').onclick=()=>{if(next!==null)load(next)}
}
