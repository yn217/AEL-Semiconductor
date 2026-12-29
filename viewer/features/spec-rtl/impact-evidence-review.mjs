// Historical evidence review. The server recomputes the binding and authorizes writes.
const endpoint='/api/v1/impact-evidence-review'
const basisLabels={
  projection:'意味射影', assumptions:'仮定', checker:'Checker',
  stimulus:'刺激', toolPolicy:'ツール方針', dependencyClosure:'依存閉包・負依存'
}
const stateLabels={
  CURRENT:'現行', STALE:'失効', PENDING_RECHECK:'再確認待ち',
  REUSE_CANDIDATE:'再利用候補', REUSED_APPROVED:'再利用承認済み', UNKNOWN:'不明'
}
const idOf=value=>typeof value==='string'?value:value?.snapshotId
const lines=value=>value.split(/\r?\n/).map(s=>s.trim()).filter(Boolean)
const unwrap=value=>value?.data??value
const previewLimit=20

// Keep the DOM bounded even when the dependency closure contains thousands of records.
export function impactEvidenceBindingPreview(data) {
  const binding=data.binding
  if(!binding)return {oldDigest:data.oldDigest,newDigest:data.newDigest,profile:data.profile,
    unresolvedScope:(data.unresolvedScope||[]).slice(0,previewLimit),reasons:(data.reasons||[]).slice(0,previewLimit)}
  const deps=binding.dependencySet||{}, records=Object.keys(deps.records||{}),
    artifacts=Object.keys(deps.evidenceArtifacts||{}), checkpoints=binding.scope?.checkpoints||[]
  return {oldDigest:binding.oldDigest,newDigest:binding.newDigest,profile:binding.profile,
    ruleVersion:binding.ruleVersion,run:binding.scope?.runRecordId,
    checkpoints:{count:binding.scope?.checkpointCount??checkpoints.length,preview:checkpoints.slice(0,previewLimit)},
    dependencies:{count:deps.recordCount??records.length,preview:Object.fromEntries(records.slice(0,previewLimit).map(k=>[k,deps.records[k]]))},
    evidenceArtifacts:{count:deps.evidenceArtifactCount??artifacts.length,preview:Object.fromEntries(artifacts.slice(0,previewLimit).map(k=>[k,deps.evidenceArtifacts[k]]))},
    oldProfileInputs:deps.oldProfileInputs,newProfileInputs:deps.newProfileInputs,
    commandDigest:deps.commandDigest,previewLimit}
}

export function impactEvidencePayload(context, fields, requestId) {
  const basis=Object.fromEntries(Object.keys(basisLabels).map(key=>[key,(fields.basis[key]||'').trim()]))
  return {
    snapshot:context.snapshot, baseline:context.baseline, run:context.run,
    expectedDigest:context.bindingDigest, expectedVersion:context.reviewVersion||0,
    requestId, actor:fields.actor.trim(), decision:fields.decision, reason:fields.reason.trim(),
    basis, inputChangeBasis:fields.inputChangeBasis, dependencyComplete:fields.dependencyComplete===true,
    unresolvedScope:lines(fields.unresolvedScope), frontier:lines(fields.frontier)
  }
}

export function createImpactEvidenceReview({request,snapshot,baseline,runId}) {
  const context={snapshot:idOf(snapshot),baseline:idOf(baseline),run:runId}
  const root=document.createElement('section')
  root.className='impact-evidence-review'
  root.setAttribute('aria-label','旧証跡の再利用レビュー')
  root.innerHTML=`
    <h3>旧証跡の再利用レビュー</h3>
    <p>旧実行結果は履歴として保持します。再利用の承認は現行の実行結果を変更しません。</p>
    <p data-status role="status" aria-live="polite"></p>
    <div data-summary></div>
    <details><summary>版と依存の根拠</summary><pre data-binding style="white-space:pre-wrap;overflow-wrap:anywhere"></pre></details>
    <details data-pages><summary>依存・証跡の全件確認</summary>
      <label>表示対象 <select data-section>
        <option value="records">依存レコード</option><option value="artifacts">証跡ファイル</option>
        <option value="checkpoints">チェックポイント</option><option value="results">実行結果</option>
        <option value="changedDependencies">変更依存</option><option value="unresolvedScope">未解決範囲</option>
      </select></label>
      <button type="button" data-first>先頭</button><button type="button" data-prev>前のページ</button><button type="button" data-next>次のページ</button>
      <p data-page-status role="status"></p><div data-page-output></div>
    </details>
    <button type="button" data-reload>最新版の判断を再読込</button>
    <form data-form>
      <label>確認者（自己申告） <input data-actor maxlength="200" required></label>
      <label>判断理由 <textarea data-reason maxlength="4000" required></textarea></label>
      <fieldset><legend>意味不変の根拠</legend><div data-basis></div></fieldset>
      <fieldset><legend>変更された入力の確認根拠</legend><div data-changes></div></fieldset>
      <label>未解決範囲（1 行に 1 件）<textarea data-unresolved maxlength="4000"></textarea></label>
      <label>探索 frontier（1 行に 1 件）<textarea data-frontier maxlength="4000"></textarea></label>
      <label><input type="checkbox" data-complete> 依存集合と負依存の探索が完了したことを確認した</label>
      <label><input type="checkbox" data-confirm> 対象の旧新版と根拠を確認した</label>
      <div>
        <button type="button" data-decision="approved">承認</button>
        <button type="button" data-decision="deferred">保留</button>
        <button type="button" data-decision="rejected">却下</button>
        <button type="button" data-decision="revoked">承認取消</button>
      </div>
    </form>`
  const el=name=>root.querySelector('[data-'+name+']')
  const basisInputs={}, changeInputs={}
  for(const [key,label] of Object.entries(basisLabels)){
    const wrapper=document.createElement('label'), input=document.createElement('textarea')
    wrapper.append(document.createTextNode(label+' '),input)
    input.maxLength=4000;el('basis').append(wrapper);basisInputs[key]=input
  }
  const buttons=[...root.querySelectorAll('[data-decision]')]
  let assessment=null,busy=false,conflict=false,disposed=false,retry=null,controller=null
  let pageController=null,pageSequence=0,nextOffset=null,currentOffset=0
  const session=typeof snapshot==='object'?snapshot?.session||'':''
  const headers={'X-SAEL-Session':session}
  const status=message=>{el('status').textContent=message}
  const fields=()=>({
    actor:el('actor').value, reason:el('reason').value,
    basis:Object.fromEntries(Object.entries(basisInputs).map(([k,v])=>[k,v.value])),
    inputChangeBasis:Object.fromEntries(Object.entries(changeInputs).map(([k,v])=>[k,v.value.trim()])),
    dependencyComplete:el('complete').checked, unresolvedScope:el('unresolved').value,
    frontier:el('frontier').value
  })
  function update(){
    const f=fields(), canWrite=!!assessment?.bindingDigest&&!busy&&!conflict&&f.actor.trim()&&f.reason.trim()&&el('confirm').checked
    const canApprove=canWrite&&f.dependencyComplete&&!lines(f.unresolvedScope).length&&!lines(f.frontier).length&&
      Object.values(f.basis).every(v=>v.trim())&&Object.values(f.inputChangeBasis).every(v=>v.trim())
    for(const b of buttons){
      const d=b.dataset.decision
      b.disabled=!(d==='approved'?canApprove:canWrite)||d==='revoked'&&assessment?.applicability!=='REUSED_APPROVED'
    }
    el('reload').disabled=busy
  }
  function show(data){
    pageController?.abort();pageSequence++;nextOffset=null
    el('page-output').replaceChildren();el('page-status').textContent='';currentOffset=0;el('prev').disabled=true
    el('pages').hidden=!data.bindingDigest
    el('next').disabled=true
    assessment=data
    const state=data.applicability
    el('summary').replaceChildren()
    const summary=document.createElement('p')
    summary.textContent=(stateLabels[state]||state||'不明')+' · Run '+(data.runId||runId)+
      ' · 判断版 '+(data.reviewVersion||0)+' · '+(data.reasons||[]).join(' / ')
    el('summary').append(summary)
    if(data.recordedResults?.length){
      const list=document.createElement('ul')
      for(const result of data.recordedResults.slice(0,previewLimit)){
        const item=document.createElement('li')
        item.textContent=[result.patternId,result.checkpointId,result.status].join(' · ')
        list.append(item)
      }
      el('summary').append(list)
      const total=data.recordedResultsCount??data.recordedResults.length
      if(total>previewLimit){
        const more=document.createElement('p')
        more.textContent='先頭 '+Math.min(previewLimit,data.recordedResults.length)+' 件を表示しています。全 '+total+' 件。'
        el('summary').append(more)
      }
    }
    if(data.review){
      const note=document.createElement('p')
      note.textContent='最新判断 '+[data.review.decision,data.review.actor,data.review.reason].filter(Boolean).join(' · ')
      el('summary').append(note)
    }
    el('binding').textContent=JSON.stringify(impactEvidenceBindingPreview(data),null,2)
    const previous=Object.fromEntries(Object.entries(changeInputs).map(([k,v])=>[k,v.value]))
    for(const key of Object.keys(changeInputs))delete changeInputs[key]
    el('changes').replaceChildren()
    for(const key of data.changedInputs||[]){
      const wrapper=document.createElement('label'),input=document.createElement('textarea')
      wrapper.append(document.createTextNode(key+' '),input)
      input.maxLength=4000;input.value=previous[key]||''
      el('changes').append(wrapper);changeInputs[key]=input
    }
    if(!Object.keys(changeInputs).length)el('changes').textContent='変更された入力はありません。'
    el('confirm').checked=false
  }
  async function page(offset){
    if(disposed||!assessment?.bindingDigest)return
    pageController?.abort();pageController=new AbortController()
    const sequence=++pageSequence, binding=assessment.bindingDigest
    nextOffset=null;el('next').disabled=true
    el('page-status').textContent='取得中…'
    try{
      const query=new URLSearchParams({...context,binding,section:el('section').value,offset:String(offset)})
      const response=await request(endpoint+'?'+query,{headers,signal:pageController.signal})
      const body=await response.json()
      if(!response.ok)throw Error(body.message||'ページを取得できません。')
      if(disposed||sequence!==pageSequence||assessment?.bindingDigest!==binding)return
      const data=unwrap(body)
      if(data.bindingDigest!==binding)throw Error('依存の版が変わりました。再読込してください。')
      const output=el('page-output');output.replaceChildren()
      for(const [index,item] of data.items.entries()){
        const card=document.createElement('details'), title=document.createElement('summary')
        const pair=Array.isArray(item)&&item.length===2&&typeof item[0]==='string'
        const value=pair?item[1]:item
        title.textContent=pair?item[0]:[value?.runId,value?.patternId,value?.checkpointId,value?.id,
          typeof value==='string'?value:null].filter(Boolean).join(' · ')||'項目 '+(offset+index+1)
        card.append(title)
        card.ontoggle=()=>{
          if(!card.open||card.childElementCount>1)return
          const fields=document.createElement('dl')
          if(value&&typeof value==='object')for(const [name,field] of Object.entries(value)){
            const term=document.createElement('dt'),description=document.createElement('dd')
            term.textContent=name;description.textContent=typeof field==='object'?JSON.stringify(field):String(field)
            fields.append(term,description)
          }
          else{const line=document.createElement('p');line.textContent=String(value??'不明');card.append(line)}
          card.append(fields)
        }
        output.append(card)
      }
      currentOffset=offset;el('prev').disabled=offset===0
      el('page-status').textContent=(data.items.length?offset+1:0)+'–'+(offset+data.items.length)+' / '+data.total+' 件'
      nextOffset=data.nextOffset;el('next').disabled=nextOffset==null
    }catch(error){
      if(!disposed&&sequence===pageSequence)el('page-status').textContent=error.message||'取得できません。'
    }
  }
  el('first').addEventListener('click',()=>page(0))
  el('prev').addEventListener('click',()=>page(Math.max(0,currentOffset-50)))
  el('next').addEventListener('click',()=>{if(nextOffset!=null)page(nextOffset)})
  el('section').addEventListener('change',()=>page(0))
  el('pages').addEventListener('toggle',()=>{if(el('pages').open)page(0)})
  async function load(){
    if(disposed||busy)return
    if(!context.snapshot||!context.baseline||!context.run){
      status('旧新版と Run を指定してください。');update();return
    }
    busy=true;update();status('取得中…')
    controller=new AbortController()
    try{
      const query=new URLSearchParams(context)
      const response=await request(endpoint+'?'+query,{headers,signal:controller.signal})
      const body=await response.json()
      if(!response.ok)throw Error(body.message||'証跡を取得できません。')
      if(disposed)return
      show(unwrap(body));conflict=false;retry=null;status('証跡を取得しました。')
    }catch(error){
      if(!disposed){conflict=true;status(error.message||'証跡を取得できません。')}
    }finally{busy=false;if(!disposed)update()}
  }
  async function save(decision){
    if(buttons.find(b=>b.dataset.decision===decision)?.disabled||!assessment)return
    const data=impactEvidencePayload({...context,bindingDigest:assessment.bindingDigest,
      reviewVersion:assessment.reviewVersion}, {...fields(),decision},'')
    const fingerprint=JSON.stringify(data)
    if(!retry||retry.fingerprint!==fingerprint)retry={fingerprint,id:crypto.randomUUID()}
    data.requestId=retry.id
    busy=true;update();status('保存中…')
    try{
      const response=await request(endpoint,{method:'POST',headers:{...headers,
        'Content-Type':'application/json','X-SAEL-Confirm':'yes'},body:JSON.stringify(data)})
      // A POST may already have committed. Do not abort it on disposal or
      // update a detached view. A newly opened view reads the journal.
      if(disposed)return
      if(response.status===409){
        conflict=true;status('版が変わりました。入力を保持しています。再読込して判断を確認してください。');return
      }
      const body=await response.json()
      if(!response.ok)throw Error(body.message||'保存できません。')
      retry=null;el('confirm').checked=false;el('complete').checked=false
      busy=false;await load()
      if(!conflict)status('判断を記録しました。')
    }catch(error){
      if(!disposed)status((error.message||'保存できません。')+' 同じ入力で再送できます。')
    }finally{busy=false;if(!disposed)update()}
  }
  el('form').addEventListener('submit',event=>event.preventDefault())
  el('form').addEventListener('input',event=>{
    if(event.target!==el('confirm'))el('confirm').checked=false
    retry=null;update()
  })
  for(const button of buttons)button.addEventListener('click',()=>save(button.dataset.decision))
  el('reload').addEventListener('click',load)
  root.dispose=()=>{disposed=true;controller?.abort();pageController?.abort()}
  update();load()
  return root
}
