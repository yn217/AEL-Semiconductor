import {verificationDraftStore} from './verification-draft-store.mjs'

const labels={not_assessed:'未評価',candidate:'候補',applicable:'適用',NA:'承認済み対象外',conflict:'競合'}

export function planGridStep(row,col,key,rowCount,colCount){
  const delta={ArrowUp:[-1,0],ArrowDown:[1,0],ArrowLeft:[0,-1],ArrowRight:[0,1]}[key]
  if(!delta||!rowCount||!colCount)return null
  return [Math.max(0,Math.min(rowCount-1,row+delta[0])),Math.max(0,Math.min(colCount-1,col+delta[1]))]
}

// Ordinals are decimal strings because the Cartesian space may exceed Number's precision.
export function validPartitionOrdinal(value,total){
  return typeof value==='string'&&typeof total==='string'&&/^(0|[1-9][0-9]{0,255})$/.test(value)&&
    /^(0|[1-9][0-9]*)$/.test(total)&&BigInt(value)<BigInt(total)
}

export function planCoverageText(c){
  if(!c||c.denominator==null)return '分母未確認'
  const rate=n=>typeof n==='number'?(n*100).toFixed(1)+'%':'未判定'
  return '分母 '+c.denominator+' · 計画 '+c.planned+' ('+rate(c.plannedRatio)+') · 承認 '+
    c.approved+' ('+rate(c.approvedRatio)+') · 承認除外 '+c.excluded+' · 未計画 '+c.unplannedCount+
    ' · 完了残 '+c.remainingCount+' · '+c.denominatorState
}

export function setupVerificationPlan(button,{request,snapshot,openRequirement,openPattern}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview verification-plan'
  dialog.setAttribute('aria-label','検証計画の観点一覧')
  dialog.innerHTML='<header><strong>検証計画 · 観点適用一覧</strong><button data-close>閉じる</button></header>'+
    '<p>leaf 要求の受入条件と17観点の独立判定台帳を表示します。セルを選ぶと根拠と判定を確認できます。検証実行の合格は示しません。</p>'+
    '<label>表示範囲 <select data-filter><option value="all">全受入条件</option><option value="unplanned">未計画の適用義務</option></select></label>'+
    '<section data-plan-coverage><strong>計画網羅性</strong><p data-plan-total></p>'+
    '<p>登録義務を分母とした暫定値です。未探索義務を含む完全性、実装、実行、PASS は未確認です。</p>'+
    '<details><summary>観点別の集合集計</summary><div data-plan-axes></div></details></section>'+
    '<p role="status"></p><div class="decision-scroll"><table><thead></thead><tbody></tbody></table></div>'+
    '<nav><button data-prev>前へ</button><span data-page></span><button data-next>次へ</button></nav>'+
    '<button data-next-unplanned type="button" disabled>次の未計画義務</button>'+
    '<section data-detail aria-label="選択した観点"></section>'
  document.body.append(dialog)
  const $=selector=>dialog.querySelector(selector)
  let controller=null,detailController=null,history=[],cursor=null,following=null
  let unplanned=[],chosenUnplanned=-1,seekRevision=0
  const proposals=new Map(),sourceLocations=new Map()
  const persisted=verificationDraftStore(sessionStorage,{...snapshot,category:'pattern-proposals'})
  for(const [id,value] of Object.entries(persisted.read())){
    try{
      const [draft]=readProposals(value,snapshot)
      if(draft.proposalId===id)proposals.set(id,draft)
    }catch{}
  }
  const draftTools=document.createElement('details'),draftList=document.createElement('div')
  const draftSummary=document.createElement('summary'),importFile=document.createElement('input')
  const exportAll=document.createElement('button'),draftStatus=document.createElement('p')
  draftSummary.textContent='パタン下書き一覧・復元'
  importFile.type='file';importFile.accept='.json,application/json'
  importFile.setAttribute('aria-label','パタン下書き JSON を復元')
  exportAll.type='button';exportAll.textContent='下書きをまとめて出力';exportAll.disabled=true
  draftStatus.setAttribute('role','status')
  draftTools.append(draftSummary,importFile,exportAll,draftStatus,draftList)
  dialog.insertBefore(draftTools,dialog.querySelector('[data-plan-coverage]'))
  function refreshDrafts(){
    draftList.replaceChildren();exportAll.disabled=!proposals.size
    draftSummary.textContent='パタン下書き一覧・復元 ('+proposals.size+')'
    for(const [id,p] of proposals){
      const row=document.createElement('p'),edit=document.createElement('button'),remove=document.createElement('button')
      edit.type=remove.type='button';edit.textContent='編集 '+id;remove.textContent='削除'
      edit.onclick=()=>openProposalEditor({snapshot,request,row:{requirementId:p.requirements[0]},
        ob:{id,condition:p.precondition,requirementSourceAnchors:p.requirementSourceAnchors,
          requirementSourceLocations:sourceLocations.get(p.requirements[0])||[]},
        cell:{obligations:p.obligationRefs.map(ref=>({id:ref,applicability:'applicable'}))},
        proposals,onSaved:()=>saveDraft(id)})
      remove.onclick=()=>{if(window.confirm('この下書きを削除しますか？')){proposals.delete(id);persisted.remove(id);refreshDrafts()}}
      row.append(edit,remove);draftList.append(row)
    }
  }
  function saveDraft(id){
    const ok=persisted.put(id,proposals.get(id))
    refreshDrafts()
    if(!ok)draftStatus.textContent='セッション保存に失敗しました。JSON を出力して保管してください。'
    return ok
  }
  refreshDrafts()
  exportAll.onclick=()=>downloadProposal({kind:'VerificationPatternProposalBundle',version:1,
    snapshotId:snapshot.snapshotId,profileId:snapshot.profileId,proposals:[...proposals.values()]},'pattern-drafts.json')
  importFile.onchange=async()=>{
    const file=importFile.files[0];if(!file)return
    try{
      if(file.size>2_000_000)throw Error('下書きファイルが大きすぎます。')
      const data=JSON.parse(await file.text())
      const restored=readProposals(data,snapshot)
      if(restored.some(p=>proposals.has(p.proposalId)))throw Error('同じ義務の下書きがあります。既存の下書きを確認してください。')
      let stored=true
      for(const p of restored){proposals.set(p.proposalId,p);if(!persisted.put(p.proposalId,p))stored=false}
      refreshDrafts();draftStatus.textContent=restored.length+' 件を未承認の下書きとして復元しました。'
      if(!stored)draftStatus.textContent+=' 一部のセッション保存に失敗しました。'
    }catch(error){draftStatus.textContent=error.message}
    finally{importFile.value=''}
  }
  async function page(token){
    controller?.abort()
    detailController?.abort()
    const active=new AbortController()
    controller=active;cursor=token;following=null
    $('tbody').replaceChildren();$('thead').replaceChildren();$('[data-detail]').replaceChildren()
    $('[data-plan-total]').textContent='取得中…';$('[data-plan-axes]').replaceChildren()
    $('[data-next-unplanned]').disabled=true
    $('[data-prev]').disabled=!history.length;$('[data-next]').disabled=true
    $('[data-page]').textContent=(history.length+1)+' ページ'
    $('[role=status]').textContent='検証計画を取得中…'
    const query=new URLSearchParams({profile:snapshot.profileId,snapshot:snapshot.snapshotId,limit:'25'})
    if($('[data-filter]').value!=='all')query.set('filter',$('[data-filter]').value)
    if(token)query.set('cursor',token)
    try{
      const response=await request('/api/v1/verification-plan?'+query,{
        signal:active.signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      const result=await response.json()
      if(!response.ok)throw Error(result.message||'取得できませんでした')
      if(active.signal.aborted)return
      if(result.snapshotId!==snapshot.snapshotId)throw Error('版が変わりました。再読み込みしてください。')
      const data=result.data
      $('[data-plan-total]').textContent=planCoverageText(data.coverage?.total)
      for(const [vp,c] of Object.entries(data.coverage?.byViewpoint||{})){
        const line=document.createElement('p');line.textContent=vp+' · '+planCoverageText(c)
        $('[data-plan-axes]').append(line)
      }
      $('[role=status]').textContent='受入条件 '+data.filteredTotal+' / '+data.total+' · 未計画の適用義務 '+data.unplannedCount+' · 分母 '+data.denominator+' 観点セル · '+
        Object.entries(data.assessmentCounts).map(([key,n])=>(labels[key]||key)+' '+n).join(' / ')
      if(data.viewpointGate)$('[role=status]').textContent+=' · 観点判定 '+(
        data.viewpointGate.status==='unknown'?'未判定':data.viewpointGate.ready?'完了':'残り '+data.viewpointGate.remaining)
      if(data.quality){
        const rate=v=>typeof v==='number'?(100*v).toFixed(1)+'%':'未判定'
        $('[role=status]').textContent+=' · 承認パタン義務参照 '+rate(data.quality.obligationMappingRate)+
          ' · 原文参照解決 '+rate(data.quality.evidenceResolutionRate)+' · 変異検出 '+rate(data.quality.mutationScore)
      }
      const header=document.createElement('tr')
      for(const name of ['要求 / 受入条件',...data.viewpoints]){
        const th=document.createElement('th');th.textContent=name;header.append(th)
      }
      $('thead').append(header)
      for(const row of data.rows){
        sourceLocations.delete(row.requirementId)
        sourceLocations.set(row.requirementId,row.sourceLocations||[])
        while(sourceLocations.size>500)sourceLocations.delete(sourceLocations.keys().next().value)
        const tr=document.createElement('tr'), first=document.createElement('td'), link=document.createElement('button')
        link.textContent=row.requirementId+' / '+row.acceptanceId
        link.onclick=()=>{dialog.close();openRequirement(row.requirementId)}
        first.append(link)
        if(row.coverage?.denominator){const info=document.createElement('small');info.textContent=planCoverageText(row.coverage);first.append(info)}
        tr.append(first)
        for(const cell of row.cells){
          const td=document.createElement('td'), control=document.createElement('button')
          control.textContent=labels[cell.assessmentState]||cell.assessmentState
          if(cell.coverage?.denominator){
            control.textContent+=' · 計画 '+cell.coverage.planned+'/'+cell.coverage.denominator+' · 承認 '+cell.coverage.approved
            control.title=planCoverageText(cell.coverage)
          }
          const missing=cell.obligations.filter(ob=>ob.applicability==='applicable'&&ob.planState==='unplanned')
          if(missing.length){
            control.textContent+=' · 未計画 '+missing.length
            control.classList.add('plan-unplanned')
            control.dataset.unplanned=''
          }
          control.setAttribute('aria-label',row.requirementId+' '+row.acceptanceId+' '+cell.viewpoint+' '+control.textContent)
          control.onclick=()=>{
            detailController?.abort()
            detailController=new AbortController()
            const detail=$('[data-detail]');detail.replaceChildren()
            const title=document.createElement('strong');title.textContent=row.requirementId+' / '+row.acceptanceId+' · '+cell.viewpoint
            detail.append(title)
            const sourcePreview=makeSourcePreview(row.sourceLocations||[],snapshot,request)
            if(sourcePreview.element)detail.append(sourcePreview.element)
            detailController.signal.addEventListener('abort',sourcePreview.dispose,{once:true})
            const coverage=document.createElement('p');coverage.textContent=planCoverageText(cell.coverage);detail.append(coverage)
            const acceptance=row.acceptance||{}
            for(const [key,label] of Object.entries({condition:'仕様条件',expected:'仕様期待値',timing:'観測時点',observables:'観測対象',exceptions:'例外'})){
              const line=document.createElement('p'), value=acceptance[key]
              line.textContent=label+' · '+(Array.isArray(value)?value.join(' / ')||'未記録':value||'未記録')
              detail.append(line)
            }
            if(!cell.obligations.length){const p=document.createElement('p');p.textContent='登録義務なし';detail.append(p)}
            for(const ob of cell.obligations){
              const p=document.createElement('p')
              p.textContent=ob.id+' · '+ob.applicability+' · '+(ob.reviewed?'承認確認済み':'要確認')+
                ' · 計画状態 '+ob.planState+' · '+ob.reason
              detail.append(p)
              const condition=document.createElement('p')
              condition.textContent='義務の条件 · '+(ob.condition||'未記録')+' · '+(ob.lifecycle||'版状態不明')
              detail.append(condition)
              const basis=document.createElement('p')
              basis.textContent='要求の原文参照 · '+(ob.requirementSourceAnchors?.join(' / ')||'未記録')+
                ' · 義務の期待値は仕様から確認してください'
              detail.append(basis)
              const source=document.createElement('button');source.type='button'
              source.textContent='要求原文を確認 · '+row.requirementId
              source.onclick=()=>{dialog.close();openRequirement(row.requirementId)}
              detail.append(source)
              const links=ob.patternLinks
              if(ob.applicability==='applicable'&&ob.planState==='unplanned'){
                if(links?.count){
                  const warning=document.createElement('p')
                  warning.textContent='参照はありますが、要求・観点またはチェックポイントの必須情報を確認できていません。'
                  detail.append(warning)
                }
                const draft=document.createElement('button');draft.type='button'
                draft.textContent=proposals.has(ob.id)?'パタン下書きを編集':'パタン下書きを作成'
                draft.onclick=()=>openProposalEditor({snapshot,request,row,ob,cell,proposals,onSaved:()=>{
                  draft.textContent='パタン下書きを編集';return saveDraft(ob.id)
                }})
                detail.append(draft)
              }
              if(links){
                const note=document.createElement('p')
                note.textContent='明示パタン参照 '+links.count+' 件（網羅性・実行合格は未判定）'
                detail.append(note)
                for(const pattern of links.patterns){
                  const jump=document.createElement('button')
                  jump.textContent=pattern.id+' · '+pattern.checkpointCount+' checkpoint'
                  jump.disabled=!openPattern
                  jump.onclick=()=>{dialog.close();openPattern(row.requirementId,pattern.id)}
                  detail.append(jump)
                }
                if(links.count>links.patterns.length){
                  const area=document.createElement('section'),more=document.createElement('button')
                  more.type='button';more.textContent='関連パタンをすべて参照'
                  area.append(more);detail.append(area)
                  const signal=detailController.signal,trail=[]
                  let token=null,busy=false
                  const load=async(cursor,previous=false)=>{
                    if(busy)return
                    busy=true;more.disabled=true
                    const buttons=[...area.querySelectorAll('button')].map(button=>[button,button.disabled])
                    for(const [button] of buttons)button.disabled=true
                    const query=new URLSearchParams({profile:snapshot.profileId,snapshot:snapshot.snapshotId,obligation:ob.id,limit:'25'})
                    if(cursor)query.set('cursor',cursor)
                    try{
                      const response=await request('/api/v1/verification-plan?'+query,{signal,headers:{'X-SAEL-Session':snapshot.session||''}})
                      const result=await response.json()
                      if(!response.ok||result.snapshotId!==snapshot.snapshotId||signal.aborted)throw Error('関連パタンを取得できません。')
                      if(previous)trail.pop();else if(cursor!==null)trail.push(token)
                      token=cursor;area.replaceChildren()
                      const caption=document.createElement('p');caption.textContent='関連パタン · '+result.data.count+' 件';area.append(caption)
                      for(const pattern of result.data.patterns){
                        const jump=document.createElement('button');jump.type='button';jump.disabled=!openPattern
                        jump.textContent=pattern.id+' · '+pattern.checkpointCount+' checkpoint · '+pattern.lifecycle
                        jump.onclick=()=>{dialog.close();openPattern(row.requirementId,pattern.id)};area.append(jump)
                      }
                      const back=document.createElement('button'),next=document.createElement('button')
                      back.textContent='前へ';back.disabled=!trail.length;back.onclick=()=>load(trail.at(-1),true)
                      next.textContent='次へ';next.disabled=!result.nextCursor;next.onclick=()=>load(result.nextCursor)
                      area.append(back,next)
                    }catch(error){
                      if(!signal.aborted){
                        const warning=document.createElement('p');warning.textContent=error.message;area.append(warning)
                        more.disabled=false
                        for(const [button,disabled] of buttons)button.disabled=disabled
                      }
                    }finally{busy=false}
                  }
                  more.onclick=()=>load(null)
                }
              }
            }
            showAssessment(detail,{request,snapshot,row,cell,signal:detailController.signal,
              onSaved:()=>page(cursor)})
          }
          td.append(control);tr.append(td)
        }
        $('tbody').append(tr)
      }
      // Arrow keys move between adjacent viewpoint cells. Tab remains available
      // for the requirement links and the review controls.
      const gridRows=[...$('tbody').rows].map(tr=>[...tr.cells].slice(1).map(td=>td.querySelector('button')))
      unplanned=gridRows.flat().filter(control=>control.hasAttribute('data-unplanned'))
      chosenUnplanned=-1
      for(const [i,control] of unplanned.entries())
        control.addEventListener('focus',()=>{chosenUnplanned=i})
      let activeCell=gridRows[0]?.[0]
      for(const [r,controls] of gridRows.entries())for(const [c,control] of controls.entries()){
        control.tabIndex=control===activeCell?0:-1
        control.addEventListener('focus',()=>{
          if(activeCell)activeCell.tabIndex=-1
          activeCell=control;control.tabIndex=0
        })
        control.addEventListener('keydown',event=>{
          const next=planGridStep(r,c,event.key,gridRows.length,controls.length)
          if(!next)return
          event.preventDefault()
          const target=gridRows[next[0]]?.[next[1]]
          target?.focus()
          target?.scrollIntoView({block:'nearest',inline:'nearest'})
        })
      }
      following=result.nextCursor;$('[data-next]').disabled=!following
      $('[data-next-unplanned]').disabled=!unplanned.length&&!following
      return true
    }catch(error){if(!active.signal.aborted)$('[role=status]').textContent=error.message}
  }
  function revealUnplanned(){
    const target=unplanned[chosenUnplanned]
    if(!target)return
    target.focus();target.click();target.scrollIntoView({block:'nearest',inline:'nearest'})
  }
  $('[data-next-unplanned]').onclick=async()=>{
    const revision=++seekRevision,seen=new Set()
    if(chosenUnplanned+1<unplanned.length){chosenUnplanned++;revealUnplanned();return}
    while(following&&revision===seekRevision){
      const next=following
      if(seen.has(next)){$('[role=status]').textContent='ページカーソルが進みません。';return}
      seen.add(next);history.push(cursor)
      if(!await page(next)||revision!==seekRevision)return
      if(unplanned.length){chosenUnplanned=0;revealUnplanned();return}
    }
    if(revision===seekRevision)$('[role=status]').textContent='以降のページに未計画義務はありません。'
  }
  $('[data-close]').onclick=()=>dialog.close()
  $('[data-filter]').onchange=()=>{++seekRevision;history=[];page(null)}
  dialog.onclose=()=>{++seekRevision;controller?.abort();detailController?.abort()}
  $('[data-prev]').onclick=()=>{++seekRevision;if(history.length)page(history.pop())}
  $('[data-next]').onclick=()=>{++seekRevision;if(following){history.push(cursor);page(following)}}
  button.onclick=()=>{++seekRevision;history=[];dialog.showModal();page(null)}
}

function downloadProposal(data,name){
  const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}))
  const link=document.createElement('a');link.href=url;link.download=name;link.click()
  setTimeout(()=>URL.revokeObjectURL(url),1000)
}

// Imported proposals are editable data only. They never establish an approved
// link or change the plan coverage denominator.
export function readProposals(data,snapshot){
  if(!data||data.snapshotId!==snapshot.snapshotId||data.profileId!==snapshot.profileId)
    throw Error('下書きの snapshot / profile が現在の画面と一致しません。')
  const list=data.kind==='VerificationPatternProposalBundle'&&data.version===1?data.proposals:
    data.kind==='VerificationPatternProposal'?[data]:null
  if(!Array.isArray(list)||!list.length||list.length>500)throw Error('下書き一覧の形式が不正です。')
  const ids=new Set(),validId=v=>typeof v==='string'&&/^[A-Za-z0-9_:.\-]{1,160}$/.test(v)
  return list.map(p=>{
    if(!p||p.kind!=='VerificationPatternProposal'||p.status!=='draft'||
      p.snapshotId!==snapshot.snapshotId||p.profileId!==snapshot.profileId||
      !Array.isArray(p.requirements)||p.requirements.length!==1||!p.requirements.every(validId)||
      !Array.isArray(p.obligationRefs)||!p.obligationRefs.length||p.obligationRefs.length>500||!p.obligationRefs.every(validId)||
      !Array.isArray(p.requirementSourceAnchors)||p.requirementSourceAnchors.length>500||!p.requirementSourceAnchors.every(validId))
      throw Error('下書きの参照情報が不正です。')
    const proposalId=p.proposalId||p.obligationRefs[0]
    if(!validId(proposalId)||ids.has(proposalId))throw Error('下書きIDが不正または重複しています。')
    ids.add(proposalId)
    const clean={kind:'VerificationPatternProposal',status:'draft',reviewState:'unreviewed',
      proposalId,snapshotId:snapshot.snapshotId,profileId:snapshot.profileId,
      requirements:[...p.requirements],obligationRefs:[...new Set(p.obligationRefs)],
      requirementSourceAnchors:[...p.requirementSourceAnchors]}
    for(const key of ['precondition','stimulus','expected','observables','timing','termination','checker']){
      if(p[key]!=null&&(typeof p[key]!=='string'||p[key].length>4000))throw Error('下書きの入力が不正です。')
      clean[key]=p[key]??''
    }
    return clean
  })
}

function makeSourcePreview(locations,snapshot,request){
  const make=(tag,text)=>{const node=document.createElement(tag);if(text!==undefined)node.textContent=text;return node}
  let controller=null
  if(!locations.length)return {element:null,dispose:()=>{}}
  const source=make('details'),select=make('select'),preview=make('pre'),load=make('button','原文を取得')
  source.append(make('summary','期待値の根拠となる仕様原文'))
  load.type='button';preview.style.cssText='white-space:pre-wrap;max-height:240px;overflow:auto'
  for(const [i,loc] of locations.entries()){
    const option=make('option',loc.id+' · '+loc.artifact+' L'+loc.span.startLine)
    option.value=String(i);select.append(option)
  }
  select.setAttribute('aria-label','仕様原文アンカー')
  select.onchange=()=>{controller?.abort();preview.textContent=''}
  load.onclick=async()=>{
    controller?.abort()
    const owner=controller=new AbortController(),loc=locations[Number(select.value)]
    if(!loc)return
    const span={...loc.span}
    if(span.endLine-span.startLine>40){span.endLine=span.startLine+40;span.endColumn=1}
    preview.textContent='取得中…'
    try{
      const response=await request('/api/v1/source-range-batch',{method:'POST',signal:owner.signal,
        headers:{'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
        body:JSON.stringify({snapshotId:snapshot.snapshotId,ranges:[{artifact:loc.artifact,hash:loc.hash,span}]})})
      if(!response.ok)throw Error('仕様原文の版または範囲を確認してください。')
      const data=await response.json()
      if(data.snapshotId!==snapshot.snapshotId||data.items?.[0]?.status!=='ok')throw Error('原文範囲を確認してください。')
      if(!owner.signal.aborted)preview.textContent=data.items[0].text+(span.endLine!==loc.span.endLine?'\n（続きは仕様原文で確認）':'')
    }catch(error){if(!owner.signal.aborted)preview.textContent=error.message}
  }
  source.append(select,load,preview)
  return {element:source,dispose:()=>controller?.abort()}
}

// Proposals remain separate from registered patterns and approvals. The plan
// session retains them across page changes; export provides an explicit handoff.
function openProposalEditor({snapshot,request=fetch,row,ob,cell,proposals,onSaved}){
  const make=(tag,text)=>{const node=document.createElement(tag);if(text!==undefined)node.textContent=text;return node}
  const initial={kind:'VerificationPatternProposal',status:'draft',proposalId:ob.id,snapshotId:snapshot.snapshotId,
    profileId:snapshot.profileId,requirements:[row.requirementId],obligationRefs:[ob.id],
    requirementSourceAnchors:ob.requirementSourceAnchors||[],precondition:ob.condition||'',
    stimulus:'',expected:'',observables:'',timing:'',termination:'',checker:'',reviewState:'unreviewed'}
  const saved=proposals.get(ob.id)||initial
  const dialog=make('dialog'),form=make('form'),status=make('p'),fields=new Map()
  dialog.className='decision-preview';dialog.style.cssText='width:min(760px,94vw);max-height:90vh;overflow:auto'
  dialog.setAttribute('aria-label','検証パタン下書き')
  status.setAttribute('role','status')
  form.append(make('h3','検証パタン下書き · '+row.requirementId),
    make('p','原文参照 · '+(initial.requirementSourceAnchors.join(' / ')||'未記録')),
    make('p','未確定の項目は空欄で保持します。入力はこのブラウザセッションに自動保存します。'))
  const sourcePreview=makeSourcePreview(ob.requirementSourceLocations||[],snapshot,request)
  if(sourcePreview.element)form.append(sourcePreview.element)
  for(const [key,label] of Object.entries({precondition:'前提条件',stimulus:'刺激・イベント順序',
    expected:'期待動作',observables:'観測対象',timing:'観測 phase・許容時間',termination:'終了条件',checker:'判定条件'})){
    const wrapper=make('label',label+' '),input=make('textarea')
    input.rows=2;input.maxLength=4000;input.value=saved[key]||'';fields.set(key,input)
    wrapper.append(input);form.append(wrapper)
  }
  const group=make('fieldset'),checks=new Map()
  group.append(make('legend','対象義務'))
  for(const item of cell.obligations||[]){
    if(item.applicability!=='applicable')continue
    const label=make('label'),check=make('input');check.type='checkbox'
    check.checked=saved.obligationRefs.includes(item.id);checks.set(item.id,check)
    label.append(check,document.createTextNode(item.id+' · '+(item.condition||'条件未記録')))
    group.append(label)
  }
  const save=make('button','下書きを保存'),reset=make('button','入力を戻す'),exportButton=make('button','JSON を出力'),close=make('button','閉じる')
  save.type='submit';reset.type=exportButton.type=close.type='button'
  const collect=()=>{
    const refs=[...checks].filter(([,c])=>c.checked).map(([id])=>id)
    if(!refs.length)throw Error('対象義務を選択してください。')
    const draft={...initial,obligationRefs:refs}
    for(const [key,input] of fields)draft[key]=input.value
    return draft
  }
  const restore=()=>{
    const value=proposals.get(ob.id)||initial
    for(const [key,input] of fields)input.value=value[key]||''
    for(const [id,check] of checks)check.checked=value.obligationRefs.includes(id)
  }
  const fingerprint=()=>JSON.stringify([[...fields].map(([key,input])=>[key,input.value]),
    [...checks].map(([id,check])=>[id,check.checked])])
  let baseline=fingerprint(),timer=null
  const original=saved
  const autosave=()=>{
    clearTimeout(timer);timer=null
    try{
      proposals.set(ob.id,collect())
      const ok=onSaved();if(ok!==false)baseline=fingerprint()
      status.textContent=ok===false?'セッション保存に失敗しました。JSON を出力してください。':'セッション下書きを保存しました。承認は未実施です。'
    }catch(error){status.textContent=error.message}
  }
  const schedule=()=>{clearTimeout(timer);timer=setTimeout(autosave,350)}
  form.addEventListener('input',schedule);form.addEventListener('change',schedule)
  form.onsubmit=event=>{
    event.preventDefault()
    autosave()
  }
  reset.onclick=()=>{
    clearTimeout(timer);timer=null;proposals.set(ob.id,original);restore();baseline=fingerprint();onSaved()
    status.textContent='編集開始時の入力に戻しました。'
  }
  exportButton.onclick=()=>{
    try{downloadProposal(collect(),'pattern-proposal.json')}
    catch(error){status.textContent=error.message}
  }
  const mayClose=()=>{
    if(timer!==null)autosave()
    return fingerprint()===baseline||window.confirm('保存できない入力を破棄して閉じますか？')
  }
  close.onclick=()=>{if(mayClose())dialog.close()}
  dialog.addEventListener('cancel',event=>{if(!mayClose())event.preventDefault()})
  form.append(group,save,reset,exportButton,close,status);dialog.append(form);document.body.append(dialog)
  dialog.onclose=()=>{clearTimeout(timer);sourcePreview.dispose();dialog.remove()};dialog.showModal()
}

async function showAssessment(parent,{request,snapshot,row,cell,signal,onSaved}){
  const section=document.createElement('section'), status=document.createElement('p')
  status.setAttribute('role','status');status.textContent='適用判定を取得中…'
  section.append(status);parent.append(section)
  const key={requirementId:row.requirementId,acceptanceId:row.acceptanceId,viewpoint:cell.viewpoint}
  async function read(){
    const query=new URLSearchParams({profile:snapshot.profileId,snapshot:snapshot.snapshotId,
      requirement:key.requirementId,acceptance:key.acceptanceId,viewpoint:key.viewpoint})
    const response=await request('/api/v1/plan-assessment?'+query,{
      signal,headers:{'X-SAEL-Session':snapshot.session||''}})
    const result=await response.json()
    if(!response.ok)throw Error(result.message||'判定を取得できません')
    return result.data
  }
  try{
    const data=await read()
    if(signal.aborted)return
    const a=data.assessment
    status.textContent=a?'台帳 '+a.status+' · '+a.decision+' · '+a.reason+
      (a.reviewer?' · 確認者 '+a.reviewer:''):'独立した適用判定は未登録です。'
    const form=document.createElement('form')
    form.innerHTML='<p>判定者名はローカルの自己申告です。原文を確認して記録してください。</p>'+
      '<label>判定 <select data-decision><option value="undecided">未決</option>'+
      '<option value="applicable">適用</option><option value="NA">対象外</option></select></label>'+
      '<label>判定者 <input type="text" data-actor maxlength="100" required></label>'+
      '<label>理由 <input type="text" data-reason maxlength="2000" required></label>'+
      '<fieldset><legend>根拠アンカー</legend></fieldset><button type="submit">判定候補を保存</button>'
    const q=s=>form.querySelector(s)
    if(a)q('[data-decision]').value=a.decision
    for(const ref of data.sourceAnchorRefs){
      const label=document.createElement('label'), input=document.createElement('input')
      input.type='checkbox';input.value=ref;input.checked=!!a?.sourceAnchorRefs?.includes(ref)
      label.append(input,document.createTextNode(ref));q('fieldset').append(label)
    }
    const send=async(action,decision,actor,reason,refs)=>{
      const body={snapshotId:snapshot.snapshotId,...key,revision:data.revision,action,decision,actor,reason}
      if(action==='draft')body.sourceAnchorRefs=refs
      const response=await request('/api/v1/plan-assessment',{method:'POST',signal,
        headers:{'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
        body:JSON.stringify(body)})
      const result=await response.json()
      if(!response.ok)throw Error(result.message||'保存できません')
      if(!signal.aborted)onSaved()
    }
    const run=async fn=>{
      try{await fn()}catch(error){if(!signal.aborted)status.textContent=error.message+'。再選択して読み直してください。'}
    }
    form.onsubmit=e=>{
      e.preventDefault()
      const refs=[...form.querySelectorAll('input[type=checkbox]:checked')].map(n=>n.value)
      run(()=>send('draft',q('[data-decision]').value,q('[data-actor]').value,q('[data-reason]').value,refs))
    }
    section.append(form)
    addPartitionPreview(section,{request,snapshot,key,signal,anchors:()=>[
      ...form.querySelectorAll('input[type=checkbox]:checked')].map(n=>n.value)})
    if(a?.status==='draft'){
      const review=document.createElement('form')
      review.innerHTML='<p>独立レビュー</p><label>確認者 <input type="text" required maxlength="100"></label>'+
        '<label>理由 <input type="text" required maxlength="2000"></label>'+
        '<button type="submit" value="approved">承認</button><button type="submit" value="rejected">却下</button>'
      review.onsubmit=e=>{
        e.preventDefault()
        const [actor,reason]=review.querySelectorAll('input')
        run(()=>send('review',e.submitter.value,actor.value,reason.value))
      }
      section.append(review)
    }
  }catch(error){if(!signal.aborted)status.textContent=error.message}
}

function addPartitionPreview(parent,{request,snapshot,key,signal,anchors}){
  const details=document.createElement('details')
  details.innerHTML='<summary>整数条件の分割候補</summary><p>上の根拠アンカーを選択し、仕様に記載された範囲と比較定数を入力します。結果は未承認の候補です。</p>'+
    '<form><label>軸 <input data-axis type="text" required placeholder="occupancy"></label>'+
    '<label>下限 <input data-low type="text" required></label>'+
    '<label>上限 <input data-high type="text" required></label>'+
    '<div data-cuts></div><button type="button" data-add>比較を追加</button>'+
    '<label>単独境界値（カンマ区切り） <input data-boundaries type="text"></label>'+
    '<button type="submit">分割を確認</button></form><div data-result role="status"></div>'+
    '<h4>保存済み候補（最新100件）</h4><div data-saved></div>'+
    '<h4>承認済み区間の組合せ</h4><button type="button" data-explore>選択した軸を展開</button>'+
    '<form data-seek><label>開始序数（0始まり） <input data-ordinal type="text" inputmode="numeric" required></label>'+
    '<button data-seek-submit disabled>指定位置へ</button><span data-seek-message role="status"></span></form>'+
    '<div data-space role="status"></div><button type="button" data-back disabled>前へ</button>'+
    '<button type="button" data-forward disabled>次へ</button>'+
    '<h4>列挙台帳</h4><label>累積予算 <input data-budget type="text" value="1000"></label>'+
    '<button type="button" data-open-frontier>選択軸の台帳を開く</button>'+
    '<button type="button" data-advance disabled>次の50件を登録</button><p data-frontier role="status"></p>'+
    '<button type="button" data-queue disabled>登録済みを見る</button>'+
    '<button type="button" data-queue-next disabled>登録一覧の次へ</button><div data-queue-list role="status"></div>'
  parent.append(details)
  const q=s=>details.querySelector(s), cuts=q('[data-cuts]'), result=q('[data-result]')
  let spaceHistory=[], spaceNext=null, spaceTotal=null, spaceSelection=[], spaceTicket=0, frontier=null, frontierTicket=0
  let queueNext=null, queueTicket=0
  function clearSpace(){
    spaceTicket++;spaceHistory=[];spaceNext=null;spaceTotal=null;spaceSelection=[]
    q('[data-back]').disabled=true;q('[data-forward]').disabled=true;q('[data-space]').replaceChildren()
    delete q('[data-space]').dataset.start
    q('[data-seek-submit]').disabled=true;q('[data-seek-message]').textContent=''
    frontierTicket++;frontier=null;q('[data-advance]').disabled=true;q('[data-frontier]').textContent=''
    queueTicket++;queueNext=null;q('[data-queue]').disabled=true;q('[data-queue-next]').disabled=true
    q('[data-queue-list]').replaceChildren()
  }
  async function saved(){
    const target=q('[data-saved]')
    try{
      const query=new URLSearchParams({profile:snapshot.profileId,snapshot:snapshot.snapshotId,
        requirement:key.requirementId,acceptance:key.acceptanceId,viewpoint:key.viewpoint})
      const response=await request('/api/v1/partition-drafts?'+query,{signal,
        headers:{'X-SAEL-Session':snapshot.session||''}})
      const payload=await response.json()
      if(!response.ok)throw Error(payload.message||'取得できません')
      if(signal.aborted)return
      clearSpace()
      target.replaceChildren()
      for(const item of payload.data.drafts){
        const line=document.createElement('div')
        line.textContent=item.result.axis+' '+item.result.lower+' ～ '+item.result.upper+' · '+
          item.result.partitions.map(p=>'['+p.lower+','+p.upper+']').join(' ')+
          ' · '+item.actor+' · '+item.reason+' · '+item.status
        const evidence=document.createElement('p')
        evidence.textContent='根拠 '+item.proposal.sourceAnchorRefs.join(', ')+' · 比較 '+
          (item.proposal.comparisons.map(c=>c.operator+' '+c.constant).join(', ')||'なし')+
          ' · 境界 '+(item.proposal.boundaries.join(', ')||'なし')+' · '+item.result.scopeDigest
        line.append(evidence)
        if(item.status==='approved'){
          const label=document.createElement('label'), check=document.createElement('input')
          check.type='checkbox';check.value=item.result.scopeDigest;check.onchange=clearSpace
          label.append(check,document.createTextNode(' 展開に使用'));line.append(label)
        }
        if(item.review)line.append(document.createTextNode(' · '+item.review.actor+' · '+item.review.reason))
        if(item.status==='draft'){
          const review=document.createElement('form')
          review.innerHTML='<label>確認者 <input type="text" required maxlength="100"></label>'+
            '<label>確認理由 <input type="text" required maxlength="2000"></label>'+
            '<button type="submit" value="approved">分割を承認</button>'+
            '<button type="submit" value="rejected">却下</button>'
          review.onsubmit=async event=>{
            event.preventDefault()
            const [actor,reason]=review.querySelectorAll('input')
            try{
              const response=await request('/api/v1/partition-review',{method:'POST',signal,
                headers:{'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
                body:JSON.stringify({snapshotId:snapshot.snapshotId,...key,scopeDigest:item.result.scopeDigest,
                  decision:event.submitter.value,actor:actor.value,reason:reason.value})})
              const payload=await response.json()
              if(!response.ok)throw Error(payload.message||'レビューを保存できません')
              if(!signal.aborted)saved()
            }catch(error){if(!signal.aborted)line.append(document.createTextNode(' · '+error.message))}
          }
          line.append(review)
        }
        target.append(line)
      }
      if(!target.children.length)target.textContent='保存済み候補なし'
    }catch(error){if(!signal.aborted)target.textContent=error.message}
  }
  details.ontoggle=()=>{if(details.open)saved()}
  async function explore(start,mode='initial'){
    const ticket=++spaceTicket, target=q('[data-space]')
    const current=target.dataset.start
    q('[data-seek-message]').textContent='組合せを取得中…'
    q('[data-seek-submit]').disabled=true
    q('[data-back]').disabled=true;q('[data-forward]').disabled=true
    try{
      const response=await request('/api/v1/partition-explore',{method:'POST',signal,
        headers:{'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
        body:JSON.stringify({snapshotId:snapshot.snapshotId,...key,scopeDigests:spaceSelection,start,limit:50})})
      const payload=await response.json()
      if(!response.ok)throw Error(payload.message||'展開できません')
      if(signal.aborted||ticket!==spaceTicket)return
      const data=payload.data
      if(mode==='push'&&current!==undefined&&current!==data.start)spaceHistory.push(current)
      if(mode==='back')spaceHistory.pop()
      spaceTotal=data.total;q('[data-seek-submit]').disabled=false
      q('[data-seek-message]').textContent=''
      target.dataset.start=data.start
      target.textContent='全 '+data.total+' 区間組合せ · 開始 '+data.start+' · 期待値は未評価'
      const list=document.createElement('ol')
      for(const row of data.rows){
        const li=document.createElement('li')
        li.textContent=row.ordinal+' · '+row.selections.map(s=>s.axis+' ['+s.lower+','+s.upper+']'+
          ' {'+s.representatives.join(', ')+'}').join(' × ')
        list.append(li)
      }
      target.append(list);spaceNext=data.next
      q('[data-back]').disabled=!spaceHistory.length;q('[data-forward]').disabled=!spaceNext
    }catch(error){
      if(!signal.aborted&&ticket===spaceTicket){
        q('[data-seek-message]').textContent=error.message
        q('[data-seek-submit]').disabled=spaceTotal===null
        q('[data-back]').disabled=!spaceHistory.length
        q('[data-forward]').disabled=!spaceNext
      }
    }
  }
  q('[data-explore]').onclick=()=>{
    const selected=[...q('[data-saved]').querySelectorAll('input[type=checkbox]:checked')].map(n=>n.value)
    clearSpace();spaceSelection=selected
    if(!selected.length){q('[data-space]').textContent='承認済みの軸を選択してください。';return}
    explore('0')
  }
  q('[data-forward]').onclick=()=>{
    if(spaceNext)explore(spaceNext,'push')
  }
  q('[data-back]').onclick=()=>{if(spaceHistory.length)explore(spaceHistory[spaceHistory.length-1],'back')}
  q('[data-seek]').onsubmit=event=>{
    event.preventDefault()
    const start=q('[data-ordinal]').value.trim(), message=q('[data-seek-message]')
    if(!validPartitionOrdinal(start,spaceTotal)){message.textContent='範囲内の整数序数を入力してください。';return}
    message.textContent=''
    const current=q('[data-space]').dataset.start
    if(start!==current)explore(start,'push')
  }
  async function updateFrontier(action){
    const selected=[...q('[data-saved]').querySelectorAll('input[type=checkbox]:checked')].map(n=>n.value)
    const target=q('[data-frontier]'), ticket=++frontierTicket
    if(!selected.length){target.textContent='承認済みの軸を選択してください。';return}
    if(action==='advance'&&!frontier)return
    const body={snapshotId:snapshot.snapshotId,...key,scopeDigests:selected,action,budget:q('[data-budget]').value.trim()}
    if(action==='advance'){body.expectedNext=frontier.next;body.limit=50}
    q('[data-open-frontier]').disabled=true;q('[data-advance]').disabled=true
    try{
      const response=await request('/api/v1/partition-frontier',{method:'POST',signal,
        headers:{'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
        body:JSON.stringify(body)})
      const payload=await response.json()
      if(!response.ok)throw Error(payload.message||'台帳を更新できません')
      if(signal.aborted||ticket!==frontierTicket)return
      frontier=payload.data
      target.textContent='登録 '+frontier.next+' / '+frontier.total+' · 予算 '+frontier.budget+
        ' · '+frontier.state+' · '+summary(frontier)
      q('[data-advance]').disabled=frontier.enumerationComplete
      q('[data-queue]').disabled=false
    }catch(error){if(!signal.aborted&&ticket===frontierTicket){frontier=null;target.textContent=error.message+'。台帳を開き直してください。'}}
    finally{q('[data-open-frontier]').disabled=false}
  }
  q('[data-open-frontier]').onclick=()=>updateFrontier('open')
  q('[data-advance]').onclick=()=>updateFrontier('advance')
  function summary(data){
    const names={queued:'未評価',proposed:'候補',approved:'承認',rejected:'却下',needs_input:'要仕様確認'}
    return Object.entries(data.counts).map(([k,n])=>(names[k]||k)+' '+n).join(' / ')+
      ' · 評価完了 '+(data.evaluationComplete?'済':'未')+' · レビュー完了 '+(data.reviewComplete?'済':'未')
  }
  async function queuePage(start){
    if(!frontier)return
    const ticket=++queueTicket, target=q('[data-queue-list]')
    q('[data-queue-next]').disabled=true;target.textContent='登録一覧を取得中…'
    try{
      const query=new URLSearchParams({profile:snapshot.profileId,snapshot:snapshot.snapshotId,
        scope:frontier.scopeDigest,start,limit:'50'})
      const response=await request('/api/v1/partition-frontier?'+query,{
        signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      const payload=await response.json()
      if(!response.ok)throw Error(payload.message||'登録一覧を取得できません')
      if(signal.aborted||ticket!==queueTicket)return
      const data=payload.data
      target.textContent='登録済み '+data.registered+' / '+data.total+' · 開始 '+start+' · '+summary(data)
      for(const row of data.rows){
        const line=document.createElement('details'), title=document.createElement('summary')
        title.textContent=row.ordinal+' · '+row.state+' · '+row.selections.map(s=>s.axis+' ['+s.lower+','+s.upper+']').join(' × ')
        line.append(title)
        if(row.assessment){
          const evidence=document.createElement('p'), a=row.assessment
          evidence.textContent=[a.expected,a.sourceAnchorRefs?.join(', '),a.actor,a.reason,a.reviewer,a.reviewReason].filter(Boolean).join(' · ')
          line.append(evidence)
        }
        const send=async(action,fields)=>{
          const response=await request('/api/v1/partition-target-assessment',{method:'POST',signal,
            headers:{'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
            body:JSON.stringify({snapshotId:snapshot.snapshotId,scopeDigest:data.scopeDigest,ordinal:row.ordinal,
              revision:row.revision,action,...fields})})
          const payload=await response.json()
          if(!response.ok)throw Error(payload.message||'評価を保存できません')
          if(!signal.aborted)queuePage(start)
        }
        const form=document.createElement('form')
        form.innerHTML='<p>上の要求根拠アンカーを選択して期待動作を記録します。</p>'+
          '<label>期待動作 <input type="text" data-expected maxlength="4000"></label>'+
          '<label>評価者 <input type="text" data-actor required maxlength="100"></label>'+
          '<label>理由 <input type="text" data-reason required maxlength="2000"></label>'+
          '<button type="submit" value="propose">候補を保存</button>'+
          '<button type="submit" value="needs_input">要仕様確認</button>'
        const field=s=>form.querySelector(s).value
        form.onsubmit=async event=>{
          event.preventDefault()
          const action=event.submitter.value, fields={actor:field('[data-actor]'),reason:field('[data-reason]')}
          if(action==='propose'){fields.expected=field('[data-expected]');fields.sourceAnchorRefs=anchors()}
          try{await send(action,fields)}catch(error){if(!signal.aborted)line.append(document.createTextNode(error.message))}
        }
        line.append(form)
        if(row.state==='proposed'){
          const review=document.createElement('form')
          review.innerHTML='<label>確認者 <input type="text" required maxlength="100"></label>'+
            '<label>理由 <input type="text" required maxlength="2000"></label>'+
            '<button type="submit" value="approved">承認</button><button type="submit" value="rejected">却下</button>'
          review.onsubmit=async event=>{
            event.preventDefault()
            const [actor,reason]=review.querySelectorAll('input')
            try{await send('review',{actor:actor.value,reason:reason.value,decision:event.submitter.value})}
            catch(error){if(!signal.aborted)line.append(document.createTextNode(error.message))}
          }
          line.append(review)
        }
        target.append(line)
      }
      queueNext=data.next;q('[data-queue-next]').disabled=!queueNext
    }catch(error){if(!signal.aborted&&ticket===queueTicket)target.textContent=error.message}
  }
  q('[data-queue]').onclick=()=>queuePage('0')
  q('[data-queue-next]').onclick=()=>{if(queueNext)queuePage(queueNext)}
  q('[data-add]').onclick=()=>{
    if(cuts.children.length>=256)return
    const row=document.createElement('div')
    row.innerHTML='<select aria-label="比較演算子"></select><input type="text" aria-label="比較定数" required>'+
      '<button type="button">削除</button>'
    for(const op of ['<','<=','>','>=','==','!=']){
      const option=document.createElement('option');option.value=op;option.textContent=op;row.querySelector('select').append(option)
    }
    row.querySelector('button').onclick=()=>row.remove()
    cuts.append(row)
  }
  q('form').onsubmit=async e=>{
    e.preventDefault()
    const body={snapshotId:snapshot.snapshotId,...key,sourceAnchorRefs:anchors(),axis:q('[data-axis]').value.trim(),
      lower:q('[data-low]').value.trim(),upper:q('[data-high]').value.trim(),
      comparisons:[...cuts.children].map(row=>({operator:row.querySelector('select').value,
        constant:row.querySelector('input').value.trim()})),
      boundaries:q('[data-boundaries]').value.split(',').map(s=>s.trim()).filter(Boolean)}
    result.textContent='計算中…'
    try{
      const response=await request('/api/v1/integer-partition-preview',{method:'POST',signal,
        headers:{'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
        body:JSON.stringify(body)})
      const responseBody=await response.json()
      if(!response.ok)throw Error(responseBody.message||'計算できません')
      if(signal.aborted)return
      const data=responseBody.data
      result.textContent='宣言範囲 '+data.domainSize+' 値 · '+data.partitions.length+' 区間 · 未承認'
      const list=document.createElement('ul')
      for(const part of data.partitions){
        const item=document.createElement('li')
        item.textContent=part.lower+' ～ '+part.upper+' · 代表 '+part.representatives.join(', ')
        list.append(item)
      }
      result.append(list)
      const save=document.createElement('form')
      save.innerHTML='<label>作成者 <input type="text" required maxlength="100"></label>'+
        '<label>理由 <input type="text" required maxlength="2000"></label><button type="submit">表示中の候補を保存</button>'
      result.append(save)
      save.onsubmit=async event=>{
        event.preventDefault()
        const [actor,reason]=save.querySelectorAll('input')
        try{
          const response=await request('/api/v1/partition-drafts',{method:'POST',signal,
            headers:{'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
            body:JSON.stringify({proposal:body,scopeDigest:data.scopeDigest,actor:actor.value,reason:reason.value})})
          const payload=await response.json()
          if(!response.ok)throw Error(payload.message||'保存できません')
          if(signal.aborted)return
          save.remove()
          const message=document.createElement('p');message.textContent='候補を保存しました。'
          result.append(message);saved()
        }catch(error){if(!signal.aborted)result.append(document.createTextNode(error.message))}
      }
    }catch(error){if(!signal.aborted)result.textContent=error.message}
  }
}
