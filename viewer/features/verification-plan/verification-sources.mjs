import {matchesJudgmentReceipt} from './judgment-receipt.mjs'
import {mountLinkedAttempts} from './linked-attempts.mjs'
import {verificationDraftStore,clearVerificationDrafts,verificationDraftStatus} from './verification-draft-store.mjs'
import {createDraftHistory} from '../gap-review/draft-history.mjs'
import {pollAnalysis} from '../../components/analysis-poll.mjs'
import {verificationAspectEvidence,svaAspectEvidence,uvmAspectEvidence} from './verification-aspect-evidence.mjs'
import {mountComparisonLayout} from '../workflow/comparison-layout.mjs'
import {antecedentSources,readAntecedents} from '../gap-review/antecedent-coverage.mjs'
export function setupVerificationSources(button,{request,snapshot,files=[],getSelection=()=>null}){
  const reports=antecedentSources(files)
  const dialog=document.createElement('dialog');dialog.className='decision-preview'
  dialog.setAttribute('aria-label','検証実装の根拠')
  dialog.innerHTML='<header><strong>検証実装の根拠</strong><button data-close>閉じる</button></header>'+
    '<p>登録された関連と原文位置を表示します。関連の存在は意味一致や実行成功を示しません。</p>'+
    '<form><label>検証パタン ID <input data-pattern required maxlength="128" placeholder="VP-FIFO-002-01"></label> <button>表示</button></form>'+
    '<p data-status role="status"></p><section data-roles></section><section data-rows></section><section data-review></section>'+
    '<nav><button data-prev>前へ</button><button data-next>次へ</button></nav>'
  document.body.append(dialog)
  const $=name=>dialog.querySelector('[data-'+name+']')
  const node=(tag,text)=>{const e=document.createElement(tag);e.textContent=text;return e}
  let controller=null,reviewController=null,roleController=null,offset=0,following=null,pattern=''
  const drafts=new Map(), histories=new Map(), decisionDrafts=new Map()
  const persisted=verificationDraftStore(sessionStorage,snapshot)
  for(const [key,entry] of Object.entries(persisted.read())){
    if(entry?.type==='semantic')drafts.set(key,entry.value)
    if(entry?.type==='decision')decisionDrafts.set(key,entry.value)
  }
  const unsavedLocally=new Set()
  function persistDraft(type,key,value){
    if(persisted.put(key,{type,value}))unsavedLocally.delete(key)
    else unsavedLocally.add(key)
    updateDraftStatus()
  }
  function removePersistedDraft(key){
    if(persisted.remove(key))unsavedLocally.delete(key)
    else unsavedLocally.add(key)
    updateDraftStatus()
  }
  let coverageController=null
  const channel=typeof BroadcastChannel==='function'?new BroadcastChannel('sael-verification-judgments'):null
  const draftStatus=document.createElement('p')
  draftStatus.setAttribute('role','status')
  dialog.querySelector('header').after(draftStatus)
  function updateDraftStatus(){
    const count=drafts.size+decisionDrafts.size
    draftStatus.textContent=verificationDraftStatus(count,unsavedLocally.size)
  }
  updateDraftStatus()
  window.addEventListener('sael:permission-revoked',()=>{
    clearVerificationDrafts(sessionStorage)
    revokeReviewAccess($('review'),false)
  })
  window.addEventListener('beforeunload',event=>{
    if(drafts.size||decisionDrafts.size||unsavedLocally.size){event.preventDefault();event.returnValue=''}
  })
  let pageItems=[], split='horizontal'
  const selectedAspects=new Map()
  function renderRoles(data){
    roleController?.abort()
    const host=$('roles'), checkpoints=node('select',''), kind=node('select',''), table=node('table',''), details=node('section','')
    const coverage=node('button','義務単位の実装網羅率'), coverageView=node('section','')
    coverage.disabled=true
    const filter=node('select','')
    filter.setAttribute('aria-label','義務の絞り込み')
    for(const [id,label] of Object.entries({all:'全義務',missing:'実装未確認（除外含む）',
      remaining:'残件（承認・除外を除く）',pending:'実装確認済み・承認待ち',stale:'判断失効'}))
      filter.add(new Option(label,id))
    filter.onchange=()=>loadCoverage()
    async function loadCoverage(start=0){
      coverageController?.abort();const signal=(coverageController=new AbortController()).signal
      coverageView.replaceChildren(node('p','義務別の証拠を集計中…'))
      try{
        const query=new URLSearchParams({snapshot:snapshot.snapshotId,pattern:data.patternId,
          coverageKind:kind.value,coverageView:filter.value,offset:String(start)})
        const response=await request('/api/v1/verification-source-inventory?'+query,
          {signal,headers:{'X-SAEL-Session':snapshot.session||''}})
        const result=await response.json()
        if(!response.ok||result.snapshotId!==snapshot.snapshotId)throw Error('網羅率を取得できません。')
        if(signal.aborted)return
        const p=result.data
        if(start>0&&start>=p.filteredCount)return loadCoverage(Math.max(0,Math.floor((p.filteredCount-1)/50)*50))
        coverageView.replaceChildren(node('strong','実装確認 '+p.implemented+' / '+p.denominator+
          (p.denominator?' ('+(100*p.implemented/p.denominator).toFixed(1)+'%)':' (割合なし)')),
          node('p','必要roleの承認済み関連と役割別の現行MATCHを要求する暫定集計です。'),
          node('p','実装承認 '+p.approved+' / '+p.denominator+
            (p.denominator?' ('+(100*p.approved/p.denominator).toFixed(1)+'%)':' (割合なし)')+
            ' · 除外 '+p.excluded+' · 残件 '+p.remaining+' · 承認待ち '+p.pendingCount),
          node('p','絞り込み結果 '+p.filteredCount+' 件'+(p.items.length?' · '+(start+1)+'–'+(start+p.items.length):'')))
        for(const row of p.items){
          const line=node('div',row.obligationId+' · '+(row.missingRoles.length?'未確認 '+row.missingRoles.join(', '):'確認済み'))
          const decisionPanel=node('details',''), summary=node('summary','実装判断 · '+row.decision)
          const findings=node('details','')
          findings.append(node('summary','不足 role の根拠'))
          const missingEntries=Object.entries(row.missingRolesByCheckpoint||{})
          for(const [checkpoint,roles] of missingEntries)
            findings.append(node('p',checkpoint+' · 未確認 '+roles.join(', ')))
          if(row.missingCheckpointCount>missingEntries.length)
            findings.append(node('p','ほか '+(row.missingCheckpointCount-missingEntries.length)+' チェックポイント'))
          const states={EXPECTATION_UNDEFINED:'計画期待値が未確定',MISMATCH:'意味判断に不一致',
            REVIEW_INCOMPLETE:'意味判断が未完了',LINK_UNAPPROVED:'関連が未承認または無効',
            STALE:'判断の対象版が失効',CURRENT_MATCH:'現行の一致判断'}
          for(const role of row.missingRoles){
            const finding=row.roleFindings?.[role],section=node('section','')
            section.append(node('strong',role))
            if(!finding)section.append(node('p','登録済みの関連がありません。未探索の可能性があります。'))
            else{
              for(const [state,count] of Object.entries(finding.counts))
                section.append(node('p',(states[state]||state)+' · '+count+' 件'))
              for(const example of finding.examples){
                const inspect=node('button',example.traceId+' · '+(states[example.state]||example.state))
                inspect.type='button';inspect.onclick=()=>review(example.traceId)
                section.append(inspect)
              }
            }
            findings.append(section)
          }
          if(row.missingRoles.length)line.append(findings)
          const reason=node('input',''), status=node('span','')
          reason.placeholder='判断理由';reason.setAttribute('aria-label',row.obligationId+' の判断理由')
          reason.maxLength=2000
          const draftId=JSON.stringify([snapshot.snapshotId,snapshot.profileId,data.patternId,p.kind,row.obligationId])
          const prior=decisionDrafts.get(draftId)
          if(prior){
            decisionPanel.open=true
            reason.value=prior.reason
            if(prior.basis!==row.basis||prior.version!==row.decisionVersion){
              status.textContent='根拠または判断版が変わりました。下書きを確認して編集してください。'
            }
          }
          reason.oninput=()=>{
            if(reason.value){
              const value={reason:reason.value,basis:row.basis,version:row.decisionVersion}
              decisionDrafts.set(draftId,value);persistDraft('decision',draftId,value)
            }else{decisionDrafts.delete(draftId);removePersistedDraft(draftId)}
            status.textContent=''
            updateDraftStatus()
          }
          decisionPanel.append(summary)
          if(row.decisionEvidence)decisionPanel.append(node('p',row.decisionEvidence.actor+' · '+
            row.decisionEvidence.at+' · '+row.decisionEvidence.reason))
          const evidence=node('details',''), evidenceTitle=node('summary','必要な意味確認と関連')
          evidence.append(evidenceTitle)
          let populated=false
          function showCheckpoints(ids,offset){
            evidence.replaceChildren(evidenceTitle)
            for(const [role,aspects] of Object.entries(p.requiredAspects||{})){
              evidence.append(node('p',role+' · '+aspects.join(', ')))
              for(const cp of ids){
                const inspect=node('button',cp+' · '+role)
                inspect.onclick=()=>loadRole(cp,role,0)
                evidence.append(inspect)
              }
            }
            if(row.checkpointCount<=row.checkpoints.length)return
            const prev=node('button','前のチェックポイント'),next=node('button','次のチェックポイント')
            const message=node('span',(offset+1)+'–'+(offset+ids.length)+' / '+row.checkpointCount)
            prev.disabled=offset===0;next.disabled=offset+ids.length>=row.checkpointCount
            evidence.append(prev,message,next)
            async function go(position){
              if(!position){showCheckpoints(row.checkpoints,0);return}
              prev.disabled=next.disabled=true
              message.textContent='取得中…'
              try{
                const query=new URLSearchParams({snapshot:snapshot.snapshotId,pattern:data.patternId,
                  obligation:row.obligationId,offset:String(position)})
                const response=await request('/api/v1/verification-source-inventory?'+query,
                  {signal,headers:{'X-SAEL-Session':snapshot.session||''}})
                const result=await response.json(),page=result.data
                if(signal.aborted)return
                if(!response.ok||result.snapshotId!==snapshot.snapshotId||page.patternId!==data.patternId||
                   page.obligationId!==row.obligationId||page.start!==position||page.total!==row.checkpointCount)
                  throw Error('チェックポイントの取得に失敗しました。')
                showCheckpoints(page.items,position)
              }catch(error){
                if(signal.aborted)return
                message.textContent=error.message
                prev.disabled=offset===0;next.disabled=offset+ids.length>=row.checkpointCount
              }
            }
            prev.onclick=()=>go(offset-10);next.onclick=()=>go(offset+ids.length)
          }
          evidence.ontoggle=()=>{
            if(!evidence.open||populated)return
            populated=true
            showCheckpoints(row.checkpoints,0)
          }
          decisionPanel.append(evidence)
          decisionPanel.append(reason)
          for(const [decision,label] of [['APPROVE','実装承認'],['EXCLUDE','除外'],['REOPEN','再開']]){
            const action=node('button',label)
            action.disabled=decision==='APPROVE'&&row.missingRoles.length>0
            action.onclick=async()=>{
              if(!reason.value.trim()){status.textContent='判断理由を入力してください。';return}
              const draft=decisionDrafts.get(draftId)
              if(!draft||draft.basis!==row.basis||draft.version!==row.decisionVersion){
                status.textContent='変更された根拠を確認し、判断理由を編集してください。';return
              }
              if(draft.decision!==decision){draft.decision=decision;draft.key=crypto.randomUUID()}
              const controls=[...decisionPanel.querySelectorAll('button:not(:disabled)'),reason]
              controls.forEach(control=>{control.disabled=true})
              try{
                const response=await request('/api/v1/implementation-approval',{method:'POST',
                  headers:{'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
                  body:JSON.stringify({snapshotId:snapshot.snapshotId,profileId:snapshot.profileId,
                    decision:{patternId:data.patternId,kind:p.kind,obligationId:row.obligationId,
                      basis:row.basis,version:row.decisionVersion,key:draft.key,decision,reason:draft.reason}})})
                if(response.status===401||response.status===403){revokeReviewAccess($('review'));return}
                const result=await response.json()
                if(!response.ok)throw Error(result.message||'保存できませんでした。')
                if(result.key!==draft.key||result.basis!==row.basis||result.version!==row.decisionVersion+1||
                   result.decision!==decision||result.obligationId!==row.obligationId)throw Error('保存結果を確認できません。')
                if(decisionDrafts.get(draftId)===draft)decisionDrafts.delete(draftId)
                removePersistedDraft(draftId)
                updateDraftStatus()
                if(!signal.aborted)loadCoverage(start)
              }catch(error){status.textContent=error.message;controls.forEach(control=>{control.disabled=false})}
            }
            decisionPanel.append(action)
          }
          decisionPanel.append(status);coverageView.append(line,decisionPanel)
        }
        const prev=node('button','前の義務'),next=node('button','次の義務')
        prev.disabled=start===0;next.disabled=p.next===null
        prev.onclick=()=>loadCoverage(Math.max(0,start-50))
        next.onclick=()=>{if(p.next!==null)loadCoverage(p.next)}
        coverageView.append(prev,next)
      }catch(error){if(!signal.aborted)coverageView.replaceChildren(node('p',error.message))}
    }
    coverage.onclick=()=>loadCoverage()
    host.replaceChildren(node('strong','チェックポイント別 role 関連状況'))
    host.append(node('p','適用種別を選択してください。関連承認は意味一致・実行・PASSを保証しません。'))
    checkpoints.setAttribute('aria-label','チェックポイント')
    kind.setAttribute('aria-label','必要 role の種別')
    for(const id of Object.keys(data.roleSummary||{}))checkpoints.add(new Option(id,id))
    kind.add(new Option('種別未選択',''))
    for(const key of Object.keys(data.roleApplicability||{}))kind.add(new Option(key,key))
    function draw(){
      roleController?.abort();details.replaceChildren()
      coverageController?.abort();coverageView.replaceChildren();coverage.disabled=!kind.value
      filter.disabled=!kind.value
      table.replaceChildren()
      const required=data.roleApplicability?.[kind.value]||[]
      if(!required.length||!checkpoints.value)return
      const head=table.createTHead().insertRow()
      for(const label of ['必要 role','承認リンク','候補','失効','未解決','意味・実行']){
        const th=document.createElement('th');th.textContent=label;head.append(th)
      }
      const body=table.createTBody(), values=data.roleSummary[checkpoints.value]||{}
      for(const role of required){
        const row=body.insertRow(), counts=values[role]||{}
        for(const value of [role,counts.approved||0,counts.candidate||0,counts.stale||0,counts.unresolved||0,'未確認'])
          row.insertCell().textContent=String(value)
        const inspect=node('button','関連を確認')
        row.cells[0].append(inspect)
        inspect.onclick=()=>loadRole(checkpoints.value,role,0)
      }
    }
    async function loadRole(checkpoint,role,start,openItem=null,origin=null){
      roleController?.abort();const signal=(roleController=new AbortController()).signal
      details.replaceChildren(node('p','関連を取得中…'))
      if(!openItem)details.scrollIntoView({block:'nearest'})
      try{
        const query=new URLSearchParams({snapshot:snapshot.snapshotId,pattern:data.patternId,
          checkpoint,role,offset:String(start)})
        const response=await request('/api/v1/verification-source-inventory?'+query,
          {signal,headers:{'X-SAEL-Session':snapshot.session||''}})
        const result=await response.json()
        if(!response.ok||result.snapshotId!==snapshot.snapshotId)throw Error('関連を取得できません。')
        if(signal.aborted)return
        const page=result.data
        const queue={...page,checkpoint,role,move:(position,edge,owner)=>
          loadRole(checkpoint,role,position,edge,owner)}
        details.replaceChildren(node('strong',checkpoint+' · '+role+' · '+page.total+' 件'))
        if(!page.items.length)details.append(node('p','登録された関連はありません。探索完了は未確認です。'))
        for(const item of page.items){
          const b=node('button',item.traceId+' · '+item.reviewState+' · '+(item.path||'原文未解決'))
          b.onclick=()=>review(item.traceId,queue);details.append(b)
        }
        const prev=node('button','前の関連'),next=node('button','次の関連')
        prev.disabled=start===0;next.disabled=page.next===null
        prev.onclick=()=>loadRole(checkpoint,role,Math.max(0,start-50))
        next.onclick=()=>{if(page.next!==null)loadRole(checkpoint,role,page.next)}
        details.append(prev,next)
        if(openItem&&page.items.length&&!origin?.aborted)
          await review(page.items[openItem==='last'?page.items.length-1:0].traceId,queue,openItem)
      }catch(error){if(!signal.aborted)details.replaceChildren(node('p',error.message))}
    }
    checkpoints.onchange=kind.onchange=draw
    host.append(checkpoints,kind,filter,coverage,coverageView,table,details);draw()
  }
  async function semantic(operation,body,signal){
    const response=await request('/api/v1/verification-semantic-review',{method:'POST',signal,
      headers:{'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
      body:JSON.stringify({operation,...body})})
    const result=await response.json()
    if(!response.ok){
      const error=Error(result.message||'判断を取得できませんでした。')
      error.status=response.status
      throw error
    }
    return result
  }
  function revokeReviewAccess(host,notify=true){
    if(notify)channel?.postMessage({type:'access-unconfirmed',snapshotId:snapshot.snapshotId,profileId:snapshot.profileId})
    reviewController?.abort()
    drafts.clear()
    decisionDrafts.clear()
    persisted.clear()
    unsavedLocally.clear()
    selectedAspects.clear()
    coverageController?.abort();roleController?.abort();$('roles').replaceChildren()
    histories.clear()
    updateDraftStatus()
    host.replaceChildren(node('p','アクセス権限を確認できません。再認可後に開き直してください。'))
    $('rows').replaceChildren()
    controller?.abort()
  }
  async function review(traceId,queue=null,direction=null){
    reviewController?.abort();reviewController=new AbortController();const signal=reviewController.signal
    const host=$('review');host.replaceChildren(node('p','判断を取得中…'))
    try{
      const data=await semantic('read',{snapshotId:snapshot.snapshotId,profileId:snapshot.profileId,traceId},signal)
      if(signal.aborted)return
      const ctx=data.context, title=node('strong',traceId+' · 意味レビュー'), status=node('p','関連レビュー '+ctx.reviewState)
      if(ctx.snapshotId!==snapshot.snapshotId||ctx.profileId!==snapshot.profileId||ctx.traceId!==traceId)
        throw Error('表示対象の版が一致しません。')
      host.replaceChildren(title,status)
      const items=queue?.items??pageItems,start=queue?.start??offset,after=queue?queue.next:following
      const move=(position,edge)=>queue?queue.move(position,edge,signal):load(position,edge)
      const index=items.findIndex(item=>item.traceId===traceId)
      const prior=node('button','前の実装'), followingButton=node('button','次の実装')
      prior.disabled=index<0||index===0&&start===0
      followingButton.disabled=index<0||(index===items.length-1&&after===null)
      prior.onclick=()=>index>0?review(items[index-1].traceId,queue,'last'):move(Math.max(0,start-50),'last')
      followingButton.onclick=()=>index<items.length-1?review(items[index+1].traceId,queue,'first'):move(after,'first')
      if(queue)host.append(node('p',queue.checkpoint+' · '+queue.role+' · '+(start+index+1)+' / '+queue.total))
      host.append(prior,followingButton)
      const aspectPreview=node('details',''), rolePicker=node('select','')
      const observedInput=node('textarea',''), expectedInput=node('textarea','')
      const compareButton=node('button','明示値を比較'), comparisonResult=node('section','')
      rolePicker.setAttribute('aria-label','比較する実装ロール')
      observedInput.setAttribute('aria-label','実装側の構造化値 JSON')
      expectedInput.setAttribute('aria-label','期待側の構造化値 JSON')
      comparisonResult.setAttribute('role','status')
      for(const role of Object.keys(ctx.roleAspects||{}))rolePicker.add(new Option(role,role))
      const resetInputs=()=>{
        const template=JSON.stringify(Object.fromEntries((ctx.roleAspects?.[rolePicker.value]||[]).map(k=>[k,null])),null,2)
        observedInput.value=expectedInput.value=template
        comparisonResult.replaceChildren()
      }
      rolePicker.onchange=resetInputs;resetInputs()
      compareButton.disabled=!rolePicker.options.length
      compareButton.onclick=async()=>{
        compareButton.disabled=rolePicker.disabled=observedInput.disabled=expectedInput.disabled=true
        try{
          const observed=JSON.parse(observedInput.value),expected=JSON.parse(expectedInput.value)
          const result=await semantic('preview-aspects',{snapshotId:ctx.snapshotId,profileId:ctx.profileId,
            traceId,traceDigest:ctx.traceDigest,role:rolePicker.value,observed,expected},signal)
          if(signal.aborted)return
          comparisonResult.replaceChildren(node('p','候補比較 · 人の承認・実行結果は未確認'))
          for(const row of result.aspects)comparisonResult.append(node('p',row.aspect+' · '+row.state))
        }catch(error){if(!signal.aborted)comparisonResult.replaceChildren(node('p',error.message))}
        finally{compareButton.disabled=rolePicker.disabled=observedInput.disabled=expectedInput.disabled=false}
      }
      aspectPreview.append(node('summary','ロール別の構造化値比較（候補）'),rolePicker,
        node('p','実装側の値'),observedInput,node('p','期待側の値'),expectedInput,compareButton,comparisonResult)
      host.append(aspectPreview)
      mountLinkedAttempts(host,ctx,request,snapshot.session,signal,id=>{
        const log=files.find(f=>f.id===id&&f.artifactKind==='log')
        if(!log||!log.lines||log.stale)return false
        jumpFromReview(log.id,{startLine:1,startColumn:1,endLine:1,endColumn:2},ctx.patternId,log.hash)
        return true
      })
      if(!ctx.expectationDefined){
        host.append(node('strong','期待値未確定 · 期待値の一致判定と実装確認の集計対象外です。'))
      }
      const comparison=node('div',''), plan=node('section',''), source=node('section',''), preview=node('pre','')
      comparison.className='verification-semantic-compare'
      comparison.append(plan,source)
      host.append(comparison)
      const layout=mountComparisonLayout(document,comparison,[plan,source],{layoutKey:'verification-sources',initial:split,onChange:value=>{split=value}})
      plan.setAttribute('aria-label','検証計画');source.setAttribute('aria-label','実装原文')
      preview.style.cssText='white-space:pre-wrap;max-height:260px;overflow:auto'
      plan.append(node('strong',ctx.patternId+' · 検証計画'))
      for(const p of ctx.preconditions)plan.append(node('p',p.id+' · '+p.text))
      for(const s of ctx.stimulus)plan.append(node('p',s.id+' · '+s.event+' · '+s.action))
      source.append(node('strong',ctx.path||ctx.artifactId))
      source.append(node('p',(ctx.relation||'関連不明')+' · '+(ctx.artifactKind||'種別不明')+' · '+ctx.profileId))
      const basis=node('details','')
      basis.append(node('summary','照合対象の版'),node('p','Snapshot '+ctx.snapshotId),
        node('p','原文 '+(ctx.sourceHash||'未解決')),node('p','関連 '+ctx.traceDigest))
      source.append(basis)
      let serial=0, syntaxSerial=0, selectedAnchor=null, selectedSva=null, renderAspectEvidence=()=>{}
      let syntaxController,excerptController,previewSpan=null
      signal.addEventListener('abort',()=>{syntaxController?.abort();excerptController?.abort()},{once:true})
      const anchorButtons=[], openSource=node('button','選択範囲を原文ビューアーで開く')
      openSource.disabled=!ctx.anchors.length
      openSource.onclick=()=>{
        const anchor=selectedAnchor||ctx.anchors[0]
        if(!anchor)return
        jumpFromReview(ctx.artifactId,previewSpan||anchor.span,ctx.patternId)
      }
      const syntax=node('section',''), inspectSyntax=node('button','選択範囲の静的UVM根拠')
      syntax.setAttribute('aria-label','静的UVM構文')
      let uvmRows=null
      inspectSyntax.disabled=!['uvm','test'].includes(ctx.artifactKind)||!ctx.anchors.length||!/\.svh?$/i.test(ctx.path)
      const inspectSva=node('button','選択範囲の静的SVA根拠')
      inspectSva.disabled=!['sva','checker','coverage'].includes(ctx.artifactKind)||!ctx.anchors.length
      inspectSyntax.onclick=()=>inspectStatic('uvm')
      inspectSva.onclick=()=>inspectStatic('sva')
      async function inspectStatic(kind,start=0,siteOffset=0){
        const anchor=selectedAnchor||ctx.anchors[0], ticket=++syntaxSerial
        syntaxController?.abort()
        const controller=syntaxController=new AbortController()
        selectedSva=null;uvmRows=null;renderAspectEvidence()
        syntax.replaceChildren(node('p','構文索引を取得中…'))
        try{
          const result=await pollAnalysis(async requestSignal=>{
            const response=await request('/api/v1/'+kind+'/'+ctx.snapshotId+'/'+ctx.artifactId+
              '?anchor='+encodeURIComponent(anchor.id)+'&offset='+start+
              (kind==='uvm'?'&siteOffset='+siteOffset:''),{signal:requestSignal,
                headers:{'X-SAEL-Session':snapshot.session||''}})
            if(!response.ok)throw Error('静的構文を取得できません。')
            return response.json()
          },{signal:controller.signal,isCurrent:()=>ticket===syntaxSerial,onWait:(state,attempt)=>{
            syntax.replaceChildren(node('p',(state==='busy'?'解析待機中':'解析中')+' · 再確認 '+attempt))
          }})
          if(!result||signal.aborted||ticket!==syntaxSerial)return
          if(result.state!=='ready'){
            syntax.replaceChildren(node('p',result.state==='failed'?'解析失敗: '+(result.message||'不明'):'解析中または待機中です。再取得してください。'))
            return
          }
          if(result.stale)throw Error('原文が失効しています。')
          if(kind==='uvm'){uvmRows=result.items;renderAspectEvidence()}
          syntax.replaceChildren(node('small','構文候補 · 実行時接続・動作・PASS は未確認'+
            (result.conditional?' · 条件付き構文あり':'')+(result.parseDiagnostics?' · 構文診断あり':'')))
          if(result.attemptImportError)syntax.append(node('p','SVA実行統計の候補ファイルを読み込めません。'))
          const jumpTo=span=>{
            jumpFromReview(ctx.artifactId,span,ctx.patternId)
          }
          for(const row of result.items){
            const item=node('details',''), caption=node('summary',
              [row.kind,row.role||row.category||'',row.name||'',row.scope||'', 'L'+row.span.startLine].filter(Boolean).join(' · '))
            const jump=node('button','構文へ移動');jump.onclick=()=>jumpTo(row.span)
            item.append(caption,jump)
            if(kind==='sva'){
              const choose=node('button','この SVA を意味比較に使用')
              choose.disabled=!['property','assert','assume','cover','restrict'].includes(row.kind)
              choose.onclick=()=>{
                selectedSva=row
                for(const b of syntax.querySelectorAll('[data-sva-choice]'))b.setAttribute('aria-pressed',String(b===choose))
                renderAspectEvidence()
              }
              choose.dataset.svaChoice='';choose.setAttribute('aria-pressed','false');item.append(choose)
              for(const [key,value] of Object.entries(row.components||{})){
                if(key==='temporal'){
                  for(const part of value||[]){
                    const link=node('button',part.kind+' · '+part.text)
                    link.onclick=()=>jumpTo(part.span);item.append(link)
                  }
                }else if(value?.span){
                  const link=node('button',key+' · '+value.text+(value.truncated?' …':''))
                  link.onclick=()=>jumpTo(value.span);item.append(link)
                }else if(typeof value==='string')item.append(node('p',key+' · '+value))
              }
              if(row.reference){
                const ref=row.reference
                if(ref.span){
                  const link=node('button','同一スコープの宣言候補 · '+ref.name)
                  link.onclick=()=>jumpTo(ref.span);item.append(link)
                  if(row.referencedProperty)item.append(node('p','参照先の構文を意味比較に表示できます。clock・disable は別々に確認してください。'))
                }else item.append(node('p','宣言参照未解決 · '+ref.name))
              }
            }
            syntax.append(item)
          }
          if(result.previousOffset!=null||result.nextOffset!=null){
            const prev=node('button','前の構文候補'),next=node('button','次の構文候補')
            prev.disabled=result.previousOffset==null;next.disabled=result.nextOffset==null
            prev.onclick=()=>inspectStatic(kind,result.previousOffset)
            next.onclick=()=>inspectStatic(kind,result.nextOffset)
            syntax.append(prev,node('span',(start+1)+'–'+(start+result.items.length)+' / '+result.total),next)
          }
          if(kind==='uvm'&&result.items.some(row=>row.reviewSiteCount>24||row.reviewLimited)){
            const previous=node('button','前の式候補'),next=node('button','次の式候補')
            previous.disabled=siteOffset===0
            next.disabled=!result.items.some(row=>row.reviewSiteCount>siteOffset+24)
            previous.onclick=()=>inspectStatic(kind,start,Math.max(0,siteOffset-24))
            next.onclick=()=>inspectStatic(kind,start,siteOffset+24)
            syntax.append(previous,node('span','各構文の式候補 '+(siteOffset+1)+'–'+(siteOffset+24)),next)
          }
          if(!result.total)syntax.append(node('p','この範囲の構文候補はありません。'))
        }catch(error){if(!signal.aborted&&ticket===syntaxSerial)syntax.replaceChildren(node('p',error.message))}
      }
      function excerpt(anchor){
        syntaxController?.abort()
        selectedAnchor=anchor;selectedSva=null;uvmRows=null;renderAspectEvidence();syntaxSerial++;syntax.replaceChildren()
        for(const entry of anchorButtons)entry.button.setAttribute('aria-pressed',String(entry.id===anchor.id))
        showRange(anchor.span)
      }
      async function showRange(s,focus=false){
        excerptController?.abort()
        const controller=excerptController=new AbortController()
        const ticket=++serial,end=Math.min(s.endLine,s.startLine+8)
        previewSpan=s
        preview.textContent='取得中…'
        if(focus)source.scrollTop=Math.max(0,preview.getBoundingClientRect().top-source.getBoundingClientRect().top+source.scrollTop-8)
        try{
          const cut=s.endLine>s.startLine+7
          const path=[ctx.artifactId,ctx.sourceHash,s.startLine,s.startColumn,end,cut?1:s.endColumn].join('/')
          const response=await request('/api/range/'+path,{signal:controller.signal})
          if(!response.ok)throw Error('原文範囲を取得できません。')
          const result=await response.json()
          if(ticket===serial&&!signal.aborted){
            preview.textContent='L'+s.startLine+' · '+(cut?'先頭8行までの抜粋\n':'')+result.text
            preview.scrollTop=0;preview.scrollLeft=0
          }
        }catch(error){if(ticket===serial&&!signal.aborted)preview.textContent=error.message}
      }
      for(const a of ctx.anchors){
        const b=node('button',a.id+' · L'+a.span.startLine)
        b.disabled=!ctx.sourceHash;b.onclick=()=>excerpt(a);anchorButtons.push({id:a.id,button:b});source.append(b)
      }
      source.append(preview,openSource,inspectSyntax,inspectSva,syntax)
      if(ctx.anchors.length&&ctx.sourceHash)excerpt(ctx.anchors[0])
      for(const cp of ctx.expected){
        plan.append(node('p',cp.id+' · '+(cp.timing||'観測時点未記録')+' · '+(cp.expected||'期待値未記録')),
          node('p','観測対象 '+(cp.observables?.join(', ')||'未記録')+' · 刺激 '+(cp.stimulusRef||'未記録')+
            ' · 検証義務 '+(cp.obligationRefs?.join(', ')||'未参照')))
      }
      if(!ctx.expected.length)plan.append(node('p','対象の期待値は未取得です。'))
      const aspect=node('select','');aspect.setAttribute('aria-label','確認項目')
      const evidence=node('section',''), previous=node('button','前の確認項目'), next=node('button','次の確認項目')
      const originalPlan=node('details','')
      originalPlan.append(node('summary','検証計画の全項目'),...[...plan.children].slice(1))
      plan.append(evidence,originalPlan)
      const progress=node('p',''), unresolved=node('button','次の未判断項目')
      progress.setAttribute('role','status')
      const pending=a=>data.judgments[a]?.state==='UNKNOWN'||data.judgments[a]?.freshness!=='CURRENT'
      unresolved.onclick=()=>{
        const options=ctx.aspects, start=options.indexOf(aspect.value)
        for(let n=1;n<=options.length;n++){
          const candidate=options[(start+n)%options.length]
          if(pending(candidate)){aspect.value=candidate;display();return}
        }
      }
      evidence.setAttribute('aria-label','計画の確認根拠')
      renderAspectEvidence=()=>{
        const changed=evidence.dataset.aspect!==aspect.value
        evidence.dataset.aspect=aspect.value
        if(changed)plan.scrollTop=0
        originalPlan.open=!uvmRows&&!selectedSva
        const facts=verificationAspectEvidence(ctx,aspect.value)
        evidence.replaceChildren(node('strong','この項目の計画上の根拠'))
        for(const fact of facts)evidence.append(node('p',fact))
        if(!facts.length)evidence.append(node('p','専用の計画情報は未記録です。原文と照合して判断してください。'))
        if(uvmRows){
          const leads=uvmAspectEvidence(uvmRows,aspect.value)
          evidence.append(node('strong','表示中の UVM 構文候補 · '+leads.length+' 件'))
          if(uvmRows.some(r=>r.reviewLimited||r.reviewSiteCount>r.reviewSites?.length))
            evidence.append(node('p','式候補を一部省略しました。原文ビューアーで残りを確認してください。'))
          if(aspect.value==='oracle'){
            const counts=new Map()
            for(const {kind} of leads)if(kind)counts.set(kind,(counts.get(kind)||0)+1)
            const copies=(counts.get('actual_copy')||0)+(counts.get('actual_dependency')||0)
            const alert=node('p','期待値生成 '+((counts.get('prediction')||0)+copies)+' · 比較 '+(counts.get('comparison')||0)+
              ' · 実測値への依存候補 '+copies+' 件')
            if(copies)alert.className='verification-oracle-warning'
            evidence.append(alert,node('small','表示範囲の識別子と構文に基づく候補です。独立性と実行結果は未確認です。'))
          }
          const list=node('div',''),more=node('button','構文候補をさらに表示')
          let shown=0
          const appendLeads=()=>{
            const end=Math.min(leads.length,shown+30)
            for(;shown<end;shown++){
              const lead=leads[shown],jump=node('button','L'+lead.span.startLine+' · '+lead.text)
              if(lead.kind){
                const group=node('div','')
                group.className='verification-expression'
                jump.title='実装原文ペインで式を表示'
                jump.onclick=()=>{
                  for(const b of list.querySelectorAll('[aria-pressed=true]'))b.setAttribute('aria-pressed','false')
                  jump.setAttribute('aria-pressed','true');showRange(lead.span,true)
                }
                jump.setAttribute('aria-pressed','false')
                if(lead.kind.startsWith('actual_'))group.classList.add('verification-oracle-warning')
                group.append(jump,node('small',lead.note));list.append(group)
              }else{
                jump.onclick=()=>jumpFromReview(ctx.artifactId,lead.span,ctx.patternId)
                list.append(jump,node('p',lead.note))
              }
            }
            more.hidden=shown>=leads.length
            more.textContent='構文候補をさらに表示 · '+shown+' / '+leads.length
          }
          more.onclick=appendLeads;appendLeads();evidence.append(list,more)
        }
        if(selectedSva){
          evidence.append(node('strong','SVA 構文候補 · '+(selectedSva.name||'property')))
          const parts=svaAspectEvidence(selectedSva,aspect.value)
          for(const part of parts){
            const b=node('button',part.label+' · '+part.text)
            b.disabled=!part.span
            if(part.span)b.onclick=()=>{
              jumpFromReview(ctx.artifactId,part.span,ctx.patternId)
            }
            evidence.append(b)
          }
          if(!parts.length)evidence.append(node('p','この項目の構文根拠は未取得です。'))
          if(aspect.value==='vacuity'){
            evidence.append(node('p','attempt・antecedent hit・失敗数は構文から判断できません。'))
            if(selectedSva.kind==='assert'&&selectedSva.name&&reports.length){
              const name=selectedSva.name,picker=node('select',''),lookup=node('button','前件成立回数を照合')
              const output=node('p','')
              picker.setAttribute('aria-label','前件成立レポート')
              for(const file of reports)picker.add(new Option(file.path,file.id))
              picker.onchange=()=>{output.textContent=''}
              lookup.onclick=async()=>{
                const file=reports[picker.selectedIndex]
                picker.disabled=lookup.disabled=true
                output.textContent='取得中…'
                try{
                  const rows=await readAntecedents(file,request,signal)
                  const hit=rows.find(row=>row.name===name)
                  output.textContent=hit?name+' · 前件成立 '+hit.count+' 回 · 同名候補（Run・インスタンス未照合）':
                    name+' · 同名の前件記録なし'
                }catch(error){if(!signal.aborted)output.textContent=error.message}
                finally{picker.disabled=lookup.disabled=false}
              }
              evidence.append(picker,lookup,output)
            }
            const results=selectedSva.assertionResults||[]
            if(!results.length)evidence.append(node('p','選択版に対応する実行統計なし'))
            for(const result of results){
              evidence.append(node('strong','実行証跡候補 · '+result.instanceRef+' · '+result.status))
              if(result.reason)evidence.append(node('p',result.reason))
              if(!result.counts)continue
              evidence.append(node('p','Run '+result.runId+' · 集計規則 '+result.toolSemanticsRef))
              const counts=result.counts
              evidence.append(node('p',Object.entries({attemptCount:'試行',nonvacuousPassCount:'非空成功',
                vacuousCount:'空成功',failCount:'失敗',disabledCount:'無効',pendingCount:'未完'})
                .map(([key,label])=>label+' '+(Number.isSafeInteger(counts[key])&&counts[key]>=0?counts[key]:'不明')).join(' · ')))
              if(counts.nonvacuousPassCount===0)evidence.append(node('p','非空成功なし。義務の充足は未確認です。'))
            }
          }
        }
        evidence.append(node('small','関連付け・意味判断・実行結果は個別に確認します。'))
      }
      previous.onclick=()=>{if(aspect.selectedIndex>0){aspect.selectedIndex--;display()}}
      next.onclick=()=>{if(aspect.selectedIndex<aspect.options.length-1){aspect.selectedIndex++;display()}}
      const labels={precondition:'前提条件',stimulus:'刺激',ordering:'順序',observation:'観測',
        sample_phase:'サンプル時点',oracle:'期待値・判定',latency:'許容遅延',reset:'リセット',
        termination:'終了条件',constraint:'制約',handshake:'ハンドシェイク',transaction_id:'取引ID',
        comparison_mask:'比較マスク',unknown_values:'X/Z',timeout:'タイムアウト',
        configuration:'構成',vacuity:'空成功'}
      if(ctx.role)title.textContent=traceId+' · '+ctx.role+' 意味レビュー'
      else status.textContent='登録リンクの role が未確定です。role を設定してから判断してください。'
      for(const a of ctx.aspects)aspect.add(new Option(labels[a]||a,a))
      const selectionKey=JSON.stringify([ctx.snapshotId,ctx.profileId,traceId,ctx.traceDigest])
      if(ctx.aspects.includes(selectedAspects.get(selectionKey)))aspect.value=selectedAspects.get(selectionKey)
      const state=node('select','');state.setAttribute('aria-label','意味判断')
      for(const s of ['UNKNOWN','MATCH','MISMATCH','PARTIAL'])state.add(new Option(s,s))
      const reason=node('textarea','');reason.setAttribute('aria-label','判断の根拠');reason.placeholder='原文と照合した根拠';reason.maxLength=2000
      const save=node('button','判断を保存'), reload=node('button','保存済み判断を再取得')
      const recovery=node('section',''), recover=node('button','旧版の下書きを現在版へ移す')
      let recoveryKey=null
      recover.onclick=()=>{
        const old=drafts.get(recoveryKey)
        if(!old||drafts.has(draftKey()))return
        state.value=old.state;reason.value=old.reason
        drafts.delete(recoveryKey);removePersistedDraft(recoveryKey);remember();display()
      }
      const discard=node('button','この項目の下書きを破棄')
      let discardArmed=false
      discard.onclick=()=>{
        if(!drafts.has(draftKey()))return
        if(!discardArmed){discardArmed=true;discard.textContent='破棄を確定';return}
        drafts.delete(draftKey());removePersistedDraft(draftKey());updateDraftStatus();display()
      }
      const confirm=node('input','');confirm.type='checkbox'
      const confirmation=node('label','');confirmation.append(confirm,' 対象版と原文を確認した')
      const undo=node('button','元に戻す'), redo=node('button','やり直す')
      let history=null
      let jBase=null
      let judgmentKey=null
      const draftKey=()=>JSON.stringify([ctx.snapshotId,ctx.profileId,ctx.traceId,ctx.traceDigest,aspect.value,data.judgments[aspect.value].version])
      function remember(record=true){
        if(record)history?.record({state:state.value,reason:reason.value})
        undo.disabled=!history?.canUndo;redo.disabled=!history?.canRedo
        drafts.set(draftKey(),{state:state.value,reason:reason.value,base:{state:jBase.state,reason:jBase.reason||''}})
        persistDraft('semantic',draftKey(),drafts.get(draftKey()))
        judgmentKey=null;confirm.checked=false;discardArmed=false
        discard.textContent='この項目の下書きを破棄';discard.disabled=false;updateDraftStatus()
      }
      function display(){
        if(!aspect.value){
          status.textContent='登録リンクの role が未確定です。role を設定してください。'
          save.disabled=previous.disabled=next.disabled=unresolved.disabled=true
          return
        }
        selectedAspects.set(selectionKey,aspect.value)
        state.querySelector('option[value="MATCH"]').disabled=aspect.value==='oracle'&&!ctx.expectationDefined
        const j=data.judgments[aspect.value];jBase=j
        const remaining=ctx.aspects.filter(pending).length
        progress.textContent='未判断・失効 '+remaining+' / '+ctx.aspects.length+' 項目'
        unresolved.disabled=remaining===0
        renderAspectEvidence()
        previous.disabled=aspect.selectedIndex<=0;next.disabled=aspect.selectedIndex>=aspect.options.length-1
        discardArmed=false;discard.textContent='この項目の下書きを破棄'
        discard.disabled=!drafts.has(draftKey())
        const currentKey=draftKey(), currentParts=JSON.parse(currentKey)
        recoveryKey=null
        if(!drafts.has(currentKey)){
          let latest=-1
          for(const key of drafts.keys()){
            const parts=JSON.parse(key)
            if(parts.length===currentParts.length&&parts.slice(0,-1).every((v,i)=>v===currentParts[i])&&
                parts.at(-1)<currentParts.at(-1)&&parts.at(-1)>latest){
              recoveryKey=key;latest=parts.at(-1)
            }
          }
        }
        recovery.replaceChildren()
        if(recoveryKey){
          const old=drafts.get(recoveryKey)
          recovery.append(node('p','旧判断版 '+JSON.parse(recoveryKey).at(-1)+' の下書き · '+old.state),
            node('pre',old.reason))
          const comparison=node('details','')
          comparison.append(node('summary','基準・下書き・現行の比較'),
            node('p','基準 '+(old.base?.state||'未記録')+' · '+(old.base?.reason||'')),
            node('p','下書き '+old.state+' · '+old.reason),
            node('p','現行 '+j.state+' · '+(j.reason||'')))
          recovery.append(comparison,recover)
        }
        const draft=drafts.get(currentKey)
        state.value=draft?.state??j.state;reason.value=draft?.reason??'';judgmentKey=null;confirm.checked=false
        history=histories.get(currentKey)??createDraftHistory({state:state.value,reason:reason.value})
        histories.set(currentKey,history);undo.disabled=!history.canUndo;redo.disabled=!history.canRedo
        status.textContent=!ctx.role?'登録リンクの role が未確定です。role を設定してください。':connectionStale?'接続状態を確認し、現行版を再取得してください。':externallyChanged?'別タブで更新されました。下書きを保持して再取得してください。':'関連レビュー '+ctx.reviewState+' · '+j.freshness+' · version '+j.version
        save.disabled=externallyChanged||connectionStale||!ctx.eligible||ctx.reviewState!=='approved'
      }
      let externallyChanged=false
      let connectionStale=!navigator.onLine
      function connectionChanged(){
        connectionStale=true
        save.disabled=true
        status.textContent=navigator.onLine?'再接続しました。現行版を再取得してください。':'接続が切れました。下書きを保持しています。'
      }
      window.addEventListener('offline',connectionChanged,{signal})
      window.addEventListener('online',connectionChanged,{signal})
      if(channel)channel.onmessage=({data:notice})=>{
        if(notice?.type==='access-unconfirmed'&&notice.snapshotId===ctx.snapshotId&&notice.profileId===ctx.profileId){revokeReviewAccess(host,false);return}
        if(notice?.snapshotId!==ctx.snapshotId||notice?.profileId!==ctx.profileId||notice?.traceId!==traceId)return
        if(!ctx.aspects.includes(notice.aspect)||notice.version<=data.judgments[notice.aspect].version)return
        externallyChanged=true
        status.textContent='別タブで判断が更新されました。下書きを保持して再取得してください。'
        save.disabled=true
      }
      aspect.onchange=display
      state.onchange=reason.oninput=()=>remember()
      function restoreHistory(value){
        state.value=value.state;reason.value=value.reason;remember(false)
      }
      undo.onclick=()=>restoreHistory(history.undo())
      redo.onclick=()=>restoreHistory(history.redo())
      let composing=false
      reason.addEventListener('compositionstart',()=>{composing=true;undo.disabled=redo.disabled=true})
      reason.addEventListener('compositionend',()=>{composing=false;remember()})
      reason.addEventListener('keydown',event=>{
        if(composing||event.isComposing||event.altKey||!(event.ctrlKey||event.metaKey))return
        const key=event.key.toLowerCase()
        const isUndo=key==='z'&&!event.shiftKey
        const isRedo=(key==='z'&&event.shiftKey)||key==='y'
        if(!isUndo&&!isRedo)return
        if(isUndo&&!history?.canUndo||isRedo&&!history?.canRedo)return
        event.preventDefault()
        restoreHistory(isUndo?history.undo():history.redo())
      })
      reason.oninput=()=>{if(!composing)remember()}
      state.onchange=()=>remember()
      reload.onclick=()=>review(traceId,queue)
      save.onclick=async()=>{
        if(connectionStale||!navigator.onLine){connectionChanged();return}
        if(!reason.value.trim()||!confirm.checked){status.textContent='判断の根拠と対象版の確認が必要です。';return}
        judgmentKey??=crypto.randomUUID()
        const savedDraftKey=draftKey()
        const navigation=[prior,followingButton,previous,next,unresolved,undo,redo]
        const disabledBefore=navigation.map(button=>button.disabled)
        for(const button of navigation)button.disabled=true
        const payload={snapshotId:ctx.snapshotId,profileId:ctx.profileId,traceId,traceDigest:ctx.traceDigest,
          aspect:aspect.value,state:state.value,reason:reason.value,version:data.judgments[aspect.value].version,key:judgmentKey}
        save.disabled=aspect.disabled=state.disabled=reason.disabled=reload.disabled=true
        const measuring=document.documentElement.hasAttribute('data-render-metrics')
        const started=measuring?performance.now():0
        const timing=(phase,outcome)=>{
          if(measuring)window.dispatchEvent(new CustomEvent('sael:operation-timing',{
            detail:{operation:'verification-save',phase,outcome,ms:performance.now()-started}}))
        }
        status.textContent='保存を受け付けました。'
        if(measuring){
          const feedback=status.textContent
          requestAnimationFrame(()=>requestAnimationFrame(()=>{
            if(!signal.aborted&&status.textContent===feedback)timing('feedback','visible')
          }))
        }
        try{
          const result=await semantic('write',{judgment:payload},signal)
          timing('commit','success')
          if(signal.aborted)return
          drafts.delete(savedDraftKey);removePersistedDraft(savedDraftKey);updateDraftStatus();data.judgments[payload.aspect]=result;display();status.textContent='保存しました · version '+result.version;channel?.postMessage({snapshotId:ctx.snapshotId,profileId:ctx.profileId,traceId,aspect:payload.aspect,version:result.version})
        }catch(error){
          if(error.status===401||error.status===403){revokeReviewAccess(host);return}
          timing('commit',signal.aborted?'interrupted':'failed')
          if(!signal.aborted){
            status.textContent='保存結果を照会中…'
            try{
              const receipt=await semantic('read',{snapshotId:ctx.snapshotId,profileId:ctx.profileId,traceId},signal)
              const judgment=receipt.judgments[payload.aspect]
              if(signal.aborted)return
              if(matchesJudgmentReceipt(judgment,payload)){
                drafts.delete(savedDraftKey);removePersistedDraft(savedDraftKey);updateDraftStatus()
                data.judgments[payload.aspect]=judgment;display()
                status.textContent='保存済みを確認しました · version '+judgment.version
                channel?.postMessage({snapshotId:ctx.snapshotId,profileId:ctx.profileId,traceId,
                  aspect:payload.aspect,version:judgment.version})
              }else{
                status.textContent='保存を確認できません。下書きを保持しています。'
                save.disabled=externallyChanged||connectionStale
              }
            }catch{
              if(!signal.aborted){
                status.textContent='保存結果を照会できません。下書きを保持しています。'
                save.disabled=externallyChanged||connectionStale
              }
            }
          }
        }
        finally{
          aspect.disabled=state.disabled=reason.disabled=reload.disabled=false
          navigation.forEach((button,index)=>{button.disabled=disabledBefore[index]})
          undo.disabled=!history?.canUndo;redo.disabled=!history?.canRedo
        }
      }
      const actions=node('section','');actions.className='verification-semantic-actions'
      actions.append(state,reason,undo,redo,confirmation,save,reload,discard)
      host.append(recovery)
      const navigation=node('div','')
      navigation.className='verification-semantic-navigation'
      navigation.append(progress,aspect,previous,next,unresolved)
      layout.controls.before(navigation)
      host.append(actions);display()
      if(direction){
        const preferred=direction==='first'?followingButton:prior
        const focus=preferred.disabled?(direction==='first'?prior:followingButton):preferred
        focus.focus({preventScroll:true})
        focus.scrollIntoView({block:'nearest'})
      }
    }catch(error){if(error.status===401||error.status===403){revokeReviewAccess(host);return}if(!signal.aborted)host.replaceChildren(node('p',error.message))}
  }
  async function load(start=0,openItem=null){
    coverageController?.abort();roleController?.abort();$('roles').replaceChildren()
    controller?.abort();reviewController?.abort();$('review').replaceChildren()
    controller=new AbortController();const signal=controller.signal
    $('status').textContent='取得中…';$('rows').replaceChildren()
    $('prev').disabled=$('next').disabled=true
    try{
      const query=new URLSearchParams({snapshot:snapshot.snapshotId,pattern,offset:String(start)})
      const response=await request('/api/v1/verification-source-inventory?'+query,{
        signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      const result=await response.json()
      if(!response.ok)throw Error(result.message||'取得できませんでした。')
      if(signal.aborted)return
      if(result.snapshotId!==snapshot.snapshotId)throw Error('snapshot が変更されました。')
      const data=result.data;offset=start;following=data.next;pageItems=data.items
      renderRoles(data)
      $('status').textContent=data.total+' 件 · '+data.profileId+' · 構文・関連の確認用'
      const selected=getSelection()
      for(const item of data.items){
        const row=node('article','')
        row.append(node('strong',item.traceId+' · '+(item.checkpointId||'パタン全体')),
          node('p',item.relation+' · '+(item.path||item.artifactId||'未解決')+' · '+item.reviewState))
        if(selected?.patternId===pattern&&selected.checkpointId&&item.checkpointId===selected.checkpointId){
          row.setAttribute('aria-current','true');row.style.borderLeft='3px solid var(--a)'
          row.append(node('small','選択中のチェックポイント'))
        }
        for(const anchor of item.anchors){
          const jump=node('button',anchor.id+' · L'+anchor.span.startLine)
          jump.onclick=()=>{
            jumpFromReview(item.artifactId,anchor.span,pattern)
          }
          row.append(jump)
        }
        if(!item.anchors.length)row.append(node('p','原文位置未解決'))
        const inspect=node('button','意味レビュー');inspect.onclick=()=>review(item.traceId);row.append(inspect)
        $('rows').append(row)
      }
      $('prev').disabled=!offset;$('next').disabled=following===null
      if(openItem&&pageItems.length)await review(pageItems[openItem==='last'?pageItems.length-1:0].traceId)
    }catch(error){if(!signal.aborted)$('status').textContent=error.message}
  }
  dialog.querySelector('form').onsubmit=e=>{e.preventDefault();pattern=$('pattern').value.trim();load()}
  $('prev').onclick=()=>load(Math.max(0,offset-50))
  $('next').onclick=()=>{if(following!==null)load(following)}
  const resume=node('button','検証実装の比較に戻る')
  resume.hidden=true
  resume.style.cssText='position:fixed;right:1rem;bottom:2.5rem;z-index:1000'
  document.body.append(resume)
  let returnPoint=null
  function jumpFromReview(artifact,span,patternId,hash){
    returnPoint={focus:document.activeElement,top:dialog.scrollTop,left:dialog.scrollLeft}
    resume.hidden=false
    dialog.close()
    window.dispatchEvent(new CustomEvent('sael:source-jump',{detail:{artifact,span,hash,search:true,
      relatedIds:[patternId],sourceContext:{snapshotId:snapshot.snapshotId,profileId:snapshot.profileId,
        projectId:snapshot.projectId}}}))
  }
  resume.onclick=()=>{
    if(!returnPoint||dialog.open)return
    const {focus,top,left}=returnPoint
    returnPoint=null;resume.hidden=true
    dialog.showModal()
    if(dialog.contains(focus))focus.focus({preventScroll:true})
    dialog.scrollTo(left,top)
  }
  $('close').onclick=()=>dialog.close()
  dialog.onclose=()=>{if(returnPoint||dialog.open)return;controller?.abort();reviewController?.abort();roleController?.abort();coverageController?.abort()}
  function open(){
    returnPoint=null;resume.hidden=true
    const selected=getSelection()
    dialog.showModal()
    if(selected?.patternId){
      pattern=selected.patternId;$('pattern').value=pattern;load()
    }
  }
  button.onclick=open
  open()
}
