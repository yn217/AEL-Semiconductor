import {request as fetch} from '../../services/connection.mjs'
import {compareJudgments,conclusionLabel} from './ai-judgment-compare.mjs'
import {aiDockPlacement,aiDockAvailableWidth} from './ai-dock-placement.mjs'
// Displays source-validated review candidates from the task runner. Results
// stay in this page session and never change an approval or execution record.
export function setupAiReviewDock(toggle,workspace,{snapshot}){
  const panel=document.createElement('aside')
  panel.id='ai-review-dock';panel.hidden=true;panel.setAttribute('aria-label','AI判断候補')
  toggle.setAttribute('aria-controls',panel.id);toggle.setAttribute('aria-expanded','false')
  const area=workspace.parentElement, results=new Map(), drafts=new Map(), targetPages=new Map()
  area.after(panel)
  let requirement=null, pinned=null, follow=true, preferredPlacement='right', placement='bottom', maximized=false, size=240, rightSize=280
  let importPreview=null, importMessage='', importTicket=0
  const node=(tag,text)=>{const el=document.createElement(tag);el.textContent=text;return el}
  const button=(text,fn)=>{const el=node('button',text);el.onclick=fn;return el}
  const key=id=>[snapshot.snapshotId,snapshot.profileId,id].join('/')
  const storageKey='sael:ai-dock:'+snapshot.projectId+':'+snapshot.profileId
  try{
    const settings=JSON.parse(localStorage.getItem(storageKey)||'{}')
    if(settings.placement==='right'||settings.placement==='bottom')preferredPlacement=settings.placement
    if(Number.isFinite(settings.size))size=Math.max(120,Math.min(480,settings.size))
    if(Number.isFinite(settings.rightSize))rightSize=Math.max(240,Math.min(320,settings.rightSize))
  }catch{}
  function save(){try{localStorage.setItem(storageKey,JSON.stringify({placement:preferredPlacement,size,rightSize}))}catch{}}
  function availableWidth(){
    const inFlowRight=panel.parentElement===area&&!panel.hidden&&panel.dataset.placement==='right'&&
      !panel.classList.contains('maximized')
    return aiDockAvailableWidth(workspace.getBoundingClientRect().width,
      inFlowRight?panel.getBoundingClientRect().width:0,inFlowRight)
  }
  function minimumWorkspace(){return workspace.classList.contains('three-pane')?1146:776}
  function canPlaceRight(){return availableWidth()>=minimumWorkspace()+240}
  function layout(){
    const resolved=aiDockPlacement(preferredPlacement,availableWidth(),minimumWorkspace())
    if(resolved!==placement){placement=resolved;maximized=false}
    const displayedSize=placement==='right'?Math.min(rightSize,Math.floor(availableWidth()-minimumWorkspace())):size
    const anchor=placement==='right'&&!maximized?workspace:area
    if(anchor.nextElementSibling!==panel)anchor.after(panel)
    panel.dataset.placement=placement;panel.classList.toggle('maximized',maximized)
    panel.style.setProperty('--ai-dock-size',displayedSize+'px')
  }
  function currentKey(){return pinned||key(requirement?.id||'')}
  function targetsFor(scope){
    let page=targetPages.get(scope)
    if(!page){
      page={items:[],next:0,selected:new Set(),support:new Map(),supportOwners:new Map(),loading:false,error:''}
      targetPages.set(scope,page)
      if(targetPages.size>20)targetPages.delete(targetPages.keys().next().value)
    }
    return page
  }
  async function loadTargets(scope,page,start=page.next){
    if(page.loading||start===null)return
    page.loading=true;page.error=''
    try{
      const id=scope.split('/').at(-1)
      const response=await fetch('/api/browse/'+snapshot.snapshotId+'/question-targets/'+id+'?start='+start)
      if(!response.ok)throw Error('関連付けを取得できません。')
      const data=await response.json()
      page.items=data.items;page.next=data.next;page.start=start
    }catch(error){page.error=error.message}
    finally{
      page.loading=false
      if(!panel.hidden&&scope===currentKey())render()
    }
  }
  function removeTarget(page,id){
    page.selected.delete(id)
    page.supportOwners.delete(id)
    page.support.delete(id)
    for(const [child,parent] of page.supportOwners){
      if(parent===id){page.selected.delete(child);page.supportOwners.delete(child)}
    }
  }
  async function loadSupport(scope,page,parent,start=0){
    let support=page.support.get(parent)
    if(!support){support={items:[],next:0,loading:false,error:''};page.support.set(parent,support)}
    if(support.loading||start===null)return
    support.loading=true;support.error=''
    try{
      const id=scope.split('/').at(-1), query=new URLSearchParams({parent,start:String(start)})
      const response=await fetch('/api/browse/'+snapshot.snapshotId+'/question-targets/'+id+'?'+query)
      if(!response.ok)throw Error('テスト・SVA関連付けを取得できません。')
      const data=await response.json()
      support.items=data.items;support.next=data.next
    }catch(error){support.error=error.message}
    finally{support.loading=false;if(!panel.hidden&&scope===currentKey())render()}
  }
  function render(){
    if(panel.hidden)return
    const editing=panel.contains(document.activeElement)&&document.activeElement.tagName==='TEXTAREA'
      ? {start:document.activeElement.selectionStart,end:document.activeElement.selectionEnd}:null
    const header=node('header',''), title=node('strong','AI判断候補 · 実行証跡とは別管理')
    const right=button('右',()=>{preferredPlacement='right';maximized=false;save();layout();render()})
    right.disabled=!canPlaceRight()
    right.title=right.disabled?'比較領域の幅が不足しています':''
    right.dataset.aiRight='true'
    const bottom=button('下',()=>{preferredPlacement='bottom';maximized=false;save();layout();render()})
    const maximize=button(maximized?'元に戻す':'最大化',()=>{maximized=!maximized;layout();render()})
    const close=button('閉じる',()=>{panel.hidden=true;toggle.setAttribute('aria-expanded','false');toggle.focus()})
    const followButton=button(follow?'選択に追従 ON':'対象を固定中',()=>{
      follow=!follow;pinned=follow?null:currentKey();render()
    })
    followButton.setAttribute('aria-pressed',String(follow))
    header.append(title,right,bottom,maximize,followButton,close)
    const content=node('div','');content.className='ai-dock-content'
    const scope=currentKey(), rows=results.get(scope)||[]
    content.append(node('p',follow?'対象 · '+(requirement?.id||'未選択'):'固定対象 · '+scope.split('/').at(-1)))
    if(!rows.length)content.append(node('p','この対象の判断候補はありません。'))
    if(rows.length>1){
      const comparison=compareJudgments(rows), box=node('section','')
      box.className='ai-judgment-compare';box.append(node('strong','複数AI判断の比較（多数決・自動承認なし）'))
      if(comparison.inputDiffers)box.append(node('p','入力版が異なる回答があります。異なる版の値は比較せず別群で表示します。'))
      for(const group of comparison.groups){
        box.append(node('p','入力 '+String(group.inputDigest).slice(0,12)+' · '+conclusionLabel[group.conclusion]+' · '+group.models.join(', ')))
        for(const item of group.evidence)box.append(node('small',(item.shared?'共通根拠 ':'根拠差 ')+item.artifactId+' L'+
          item.span.startLine+'–'+item.span.endLine+' · '+item.models.join(', ')))
      }
      content.append(box)
    }
    for(const result of rows){
      const card=node('article','')
      const verdict={supported:'現入力で支持',contradicted:'反証候補',insufficient:'判断材料不足'}[result.verdict]||'未判定'
      card.append(node('strong',result.targetId+' · '+verdict),node('p',result.summary),
        node('small','モデル '+result.modelId+' · '+result.snapshotId.slice(0,12)))
      for(const finding of result.findings||[]){
        const row=node('section','')
        row.append(node('p',finding.severity+' · '+finding.category+' · '+finding.issue),
          node('blockquote',finding.quote),node('small','影響 · '+finding.impact))
        const jump=button('原文 L'+finding.span.startLine+'–'+finding.span.endLine,()=>{
          window.dispatchEvent(new CustomEvent('sael:source-jump',{detail:{artifact:finding.artifactId,
            span:finding.span,relatedIds:[result.requirementId],search:true}}))
        })
        jump.disabled=!finding.artifactId;row.append(jump);card.append(row)
      }
      if(result.limitations?.length)card.append(node('small','制約 · '+result.limitations.join(' / ')))
      content.append(card)
    }
    const question=node('label','追加質問の下書き（ローカル）'), input=document.createElement('textarea')
    input.value=drafts.get(scope)||'';input.maxLength=4000
    input.oninput=()=>{
      drafts.delete(scope);drafts.set(scope,input.value)
      if(drafts.size>20)drafts.delete(drafts.keys().next().value)
    }
    question.append(input);content.append(question)
    if(scope.split('/').at(-1)){
      const page=targetsFor(scope), choices=node('fieldset','')
      choices.append(node('legend','質問に含める関連付け（最大20件）'))
      for(const item of page.items){
        const label=node('label',''), check=document.createElement('input')
        check.type='checkbox';check.dataset.target=item.id;check.checked=page.selected.has(item.id)
        check.onchange=()=>{
          if(check.checked&&page.selected.size>=20){check.checked=false;return}
          if(check.checked)page.selected.add(item.id);else removeTarget(page,item.id)
          render()
          panel.querySelector('[data-target="'+item.id+'"]')?.focus({preventScroll:true})
        }
        label.append(check,node('span',' '+item.id+' · '+item.relation+' → '+item.to.id+' · '+item.reviewState))
        choices.append(label)
        if(item.relation==='verified_by'&&page.selected.has(item.id)){
          const support=page.support.get(item.id), group=node('div','')
          if(!support){
            group.append(button('テスト・SVA関連付けを取得',()=>{loadSupport(scope,page,item.id);render()}))
          }else{
            for(const child of support.items){
              const row=node('label',''), box=document.createElement('input')
              box.type='checkbox';box.dataset.target=child.id;box.checked=page.selected.has(child.id)
              box.onchange=()=>{
                if(box.checked&&page.selected.size>=20){box.checked=false;return}
                if(box.checked){page.selected.add(child.id);page.supportOwners.set(child.id,item.id)}
                else removeTarget(page,child.id)
                render();panel.querySelector('[data-target="'+child.id+'"]')?.focus({preventScroll:true})
              }
              row.append(box,node('span',' '+child.id+' · '+child.relation+' → '+child.to.id+' · '+child.reviewState))
              group.append(row)
            }
            if(support.error)group.append(node('p',support.error))
            if(support.next!==null){
              const more=button(support.loading?'取得中…':support.error?'再試行':'次のテスト・SVA',
                ()=>{loadSupport(scope,page,item.id,support.next);render()})
              more.disabled=support.loading;group.append(more)
            }
            if(support.next!==0)group.append(button('先頭のテスト・SVAへ',()=>{loadSupport(scope,page,item.id,0);render()}))
          }
          choices.append(group)
        }
      }
      if(page.error)choices.append(node('p',page.error))
      if(page.next!==null){
        const more=button(page.loading?'取得中…':page.error?'再試行':'関連付けを取得',()=>{loadTargets(scope,page);render()})
        more.disabled=page.loading;choices.append(more)
      }
      if(page.start>0){
        const first=button('先頭へ',()=>{loadTargets(scope,page,0);render()})
        first.disabled=page.loading;choices.append(first)
      }
      if(page.selected.size){
        const selected=node('p','選択中 ')
        for(const id of page.selected)selected.append(button(id+' ×',()=>{removeTarget(page,id);render()}))
        choices.append(selected)
      }
      content.append(choices)
      if(page.next===0&&!page.loading&&!page.error)queueMicrotask(()=>loadTargets(scope,page))
    }
    const exportQuestion=button('質問の保存内容を確認',async()=>{
      const data={snapshotId:snapshot.snapshotId,profileId:snapshot.profileId,requirementId:scope.split('/').at(-1),
        targetRefs:[...targetsFor(scope).selected],question:input.value}
      exportQuestion.disabled=true
      try{
        const response=await fetch('/api/v1/ai-question-preview',{method:'POST',headers:{'Content-Type':'application/json',
          'X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},body:JSON.stringify(data)})
        if(!response.ok){
          const problem=await response.json().catch(()=>({}))
          const reasons={'Too many source anchors':'原文アンカーが40件を超えています。関連付けを減らしてください。',
            'Too many anchor references':'アンカー参照数が上限を超えています。関連付けを減らしてください。',
            'Selected verification patterns exceed the export limit':'検証パタンが64 KiBを超えています。選択を減らしてください。'}
          throw Error(reasons[problem.message]||'対象または版を検査できませんでした。')
        }
        const bundle=await response.json()
        if(!content.isConnected||scope!==currentKey())return
        const preview=node('details','');preview.open=true
        if(bundle.unavailableAnchors?.length){
          const warning=node('p','取得できない原文アンカー '+bundle.unavailableAnchors.length+' 件。質問 JSON の unavailableAnchors を確認してください。')
          warning.setAttribute('role','status');content.append(warning)
        }
        preview.append(node('summary','保存する質問と原文'),node('pre',JSON.stringify(bundle,null,2)),
          button('確認して JSON に保存',()=>saveBundle(bundle)))
        content.append(preview)
      }catch(error){content.append(node('p',error.message))}
      finally{exportQuestion.disabled=!input.value.trim()}
    })
    function saveBundle(data){
      const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}))
      const link=document.createElement('a');link.href=url;link.download='sael-question.json';link.click()
      setTimeout(()=>URL.revokeObjectURL(url),1000)
    }
    exportQuestion.disabled=!input.value.trim()
    input.addEventListener('input',()=>{exportQuestion.disabled=!input.value.trim()})
    content.append(exportQuestion)
    const importBox=node('details',''), heading=node('summary','回答 JSON を取り込む')
    importBox.append(heading)
    const picker=document.createElement('input');picker.type='file';picker.accept='.json,application/json'
    picker.setAttribute('aria-label','回答 JSON ファイル')
    const validate=button('ローカルで検査',async()=>{
      const file=picker.files?.[0]
      if(!file)return
      const ticket=++importTicket
      importPreview=null;importMessage='検査中…';validate.disabled=true
      try{
        if(file.size>1024*1024)throw Error('回答は 1 MiB 以下にしてください。')
        const answer=JSON.parse(await file.text())
        if(answer.requirementId!==scope.split('/').at(-1))throw Error('固定対象または選択要求が一致しません。')
        const response=await fetch('/api/v1/ai-answer-preview',{method:'POST',headers:{'Content-Type':'application/json',
          'X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},body:JSON.stringify(answer)})
        if(!response.ok)throw Error('版、対象、引用元を検査できませんでした。')
        const result=await response.json()
        if(ticket!==importTicket)return
        importPreview={scope,result};importMessage='引用元を検査しました。候補として追加できます。'
      }catch(error){if(ticket===importTicket)importMessage=error.message}
      finally{if(ticket===importTicket){render();panel.querySelector('.ai-import')?.setAttribute('open','')}}
    })
    validate.disabled=true
    picker.onchange=()=>{++importTicket;importPreview=null;importMessage='';validate.disabled=!picker.files?.length}
    importBox.className='ai-import';importBox.append(picker,validate)
    if(importMessage)importBox.append(node('p',importMessage))
    if(importPreview?.scope===scope){
      importBox.append(node('strong',importPreview.result.modelId),node('p',importPreview.result.summary),
        button('判断候補に追加',()=>{
          const result=importPreview.result
          importPreview=null;importMessage='候補に追加しました。'
          window.dispatchEvent(new CustomEvent('sael:ai-review',{detail:result}))
        }))
    }
    content.append(importBox)
    const resize=document.createElement('input');resize.type='range'
    resize.min=placement==='right'?'240':'120';resize.max=placement==='right'?String(Math.min(320,Math.floor(availableWidth()-minimumWorkspace()))):'480'
    resize.value=String(placement==='right'?rightSize:size)
    resize.setAttribute('aria-label','AI判断パネルの寸法')
    resize.oninput=()=>{
      if(placement==='right')rightSize=Number(resize.value);else size=Number(resize.value)
      panel.style.setProperty('--ai-dock-size',resize.value+'px')
    }
    resize.onchange=save
    panel.replaceChildren(header,resize,content)
    if(editing){
      input.focus({preventScroll:true})
      input.setSelectionRange(editing.start,editing.end)
    }
  }
  function show(){panel.hidden=false;toggle.setAttribute('aria-expanded','true');layout();render()}
  toggle.onclick=()=>panel.hidden?(show()):(()=>{panel.hidden=true;toggle.setAttribute('aria-expanded','false')})()
  function refreshLayout(){
    if(panel.hidden)return
    const wasRight=placement==='right'
    layout()
    if(wasRight!==(placement==='right'))render()
    const right=panel.querySelector('[data-ai-right]')
    if(right){right.disabled=!canPlaceRight();right.title=right.disabled?'比較領域の幅が不足しています':''}
  }
  let frame=0
  const scheduleLayout=()=>{if(!frame)frame=requestAnimationFrame(()=>{frame=0;refreshLayout()})}
  new ResizeObserver(scheduleLayout).observe(area)
  new MutationObserver(scheduleLayout).observe(workspace,{attributes:true,attributeFilter:['class']})
  window.addEventListener('resize',scheduleLayout)
  window.addEventListener('sael:ai-review',({detail:result})=>{
    if(!result||result.snapshotId!==snapshot.snapshotId||result.profileId!==snapshot.profileId||!result.requirementId)return
    const scope=key(result.requirementId), rows=results.get(scope)||[]
    results.delete(scope);results.set(scope,[...rows.filter(r=>r.inputDigest!==result.inputDigest),result].slice(-20))
    if(results.size>20)results.delete(results.keys().next().value)
    if(!follow||requirement?.id!==result.requirementId){follow=false;pinned=scope}
    show()
  })
  return {update(id){if(requirement?.id===id)return;requirement={id};if(follow)render()}}
}
