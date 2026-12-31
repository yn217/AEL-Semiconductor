import {compareJudgments,conclusionLabel,judgmentScopeKey} from './ai-judgment-compare.mjs'
import {restoreDecisionFocus} from '../../components/accessibility.mjs'

const list=value=>Array.isArray(value)?value:[]
const text=value=>typeof value==='string'?value:''
const spanFields=['startLine','startColumn','endLine','endColumn']
const located=f=>!!f?.artifactId&&spanFields.every(k=>Number.isSafeInteger(f.span?.[k])&&f.span[k]>0)
const locationKey=f=>located(f)?JSON.stringify([f.artifactId,...spanFields.map(k=>f.span[k])]):null
const verdictLabel={supported:'現入力で支持',contradicted:'反証候補',insufficient:'判断材料不足'}
const scopeLabel={snapshotId:'snapshot',profileId:'profile',requirementId:'要求',targetId:'対象',inputDigest:'入力版',sourceScopeDigest:'原文範囲',instanceId:'instance',questionId:'質問'}

// The conflict-review adapter returns findings rather than claims. Keep their
// source locations and the answer summary distinct when presenting them.
export function evidenceClaims(result){
  if(list(result?.claims).length)return result.claims.filter(c=>c&&text(c.stableId)).map(c=>({
    id:c.stableId, alignment:text(c.field)?'field:'+c.field:'claim:'+c.stableId, statement:text(c.statement),
    field:text(c.field),classification:text(c.classification),
    conditions:list(c.conditions), evidence:list(c.anchors), counterevidence:list(c.counterevidence)
  }))
  const claims=[{id:'summary',alignment:'summary',statement:text(result?.summary),conditions:[],
    evidence:[],counterevidence:list(result?.counterevidence),unconfirmed:[]}]
  for(const [index,f] of list(result?.findings).entries()){
    if(!f||typeof f!=='object')continue
    const location=locationKey(f)
    claims.push({id:'finding:'+index,alignment:location?'source:'+location:'unlocated:'+index,
      statement:[text(f.category),text(f.issue),text(f.impact)].filter(Boolean).join(' · '),conditions:[],
    // An answer-level verdict does not establish the role of each citation.
    evidence:[],counterevidence:[],references:[f]})
  }
  return claims
}

export function evidenceGroups(results){
  const groups=new Map()
  for(const [index,result] of results.entries()){
    const key=judgmentScopeKey(result,index)
    if(!groups.has(key))groups.set(key,{key,results:[],alignments:new Map()})
    const group=groups.get(key), answerIndex=group.results.length
    group.results.push(result)
    for(const claim of evidenceClaims(result)){
      if(!group.entries)group.entries=[]
      group.entries.push({answerIndex,claim})
    }
  }
  return [...groups.values()].map(g=>{
    const entries=g.entries||[], parents=entries.map((_,i)=>i), anchors=new Map()
    function root(i){while(parents[i]!==i){parents[i]=parents[parents[i]];i=parents[i]}return i}
    entries.forEach(({claim},i)=>{
      for(const anchor of claim.evidence){
        const id=text(anchor?.anchorId)||locationKey(anchor)
        if(!id)continue
        if(!anchors.has(id))anchors.set(id,[])
        anchors.get(id).push(i)
      }
    })
    const shared=[]
    for(const [id,indices] of anchors){
      if(new Set(indices.map(i=>entries[i].answerIndex)).size<2)continue
      const first=root(indices[0])
      for(const i of indices)parents[root(i)]=first
      shared.push([id,indices[0]])
    }
    const sharedByRoot=new Map()
    for(const [id,i] of shared){const r=root(i);if(!sharedByRoot.has(r))sharedByRoot.set(r,[]);sharedByRoot.get(r).push(id)}
    const alignments=new Map()
    entries.forEach((entry,i)=>{
      const ids=sharedByRoot.get(root(i))
      const key=ids?'anchor:'+JSON.stringify(ids.sort()):entry.claim.alignment
      if(!alignments.has(key))alignments.set(key,[])
      alignments.get(key).push(entry)
    })
    const {entries:unused,...group}=g
    return {...group,alignments:[...alignments.entries()]}
  })
}

const answerIdentities=new WeakMap()
const immutableAnswers=new WeakSet()
export function immutableJudgment(value){
  const copy=structuredClone(value),stack=[copy],seen=new WeakSet()
  while(stack.length){
    const item=stack.pop()
    if(!item||typeof item!=='object'||seen.has(item))continue
    seen.add(item);for(const child of Object.values(item))stack.push(child)
    Object.freeze(item)
  }
  immutableAnswers.add(copy)
  return copy
}
export function judgmentAnswerIdentity(result){
  if(answerIdentities.has(result))return answerIdentities.get(result)
  // Legacy answers may lack an artifact digest. Bind their notes to the
  // displayed content so a later attempt cannot inherit a previous decision.
  const answer=result.rawArtifactDigest||JSON.stringify([result.summary,result.verdict,
    result.claims??null,result.findings??null,result.limitations??null])
  const key=JSON.stringify([result.inputDigest,result.taskId??null,result.attemptId??null,
    result.passId??null,result.modelId??null,answer])
  if(immutableAnswers.has(result))answerIdentities.set(result,key)
  return key
}

// Presentation isolation complements the server's independent-input checks.
// A new answer changes the merge fingerprint and requires another explicit merge.
export function blindReviewView(rows, selectedLane, mergedFingerprint){
  const blind=rows.some(r=>r.reviewRole==='independent_review')
  const fingerprint=JSON.stringify(rows.map(judgmentAnswerIdentity))
  const lanes=rows.map((r,i)=>({id:judgmentAnswerIdentity(r),label:(r.passId||'pass 不明')+' · '+(r.modelId||'モデル不明')+' · '+(i+1)}))
  const merged=blind&&mergedFingerprint===fingerprint
  const lane=lanes.some(l=>l.id===selectedLane)?selectedLane:lanes[0]?.id
  return {blind,merged,fingerprint,lanes,lane,rows:!blind||merged?rows:rows.filter(r=>judgmentAnswerIdentity(r)===lane)}
}

export function decisionKey(result,claim){
  return JSON.stringify([result.snapshotId,result.profileId,result.instanceId??null,result.requirementId,result.targetId,result.inputDigest,
    judgmentAnswerIdentity(result),claim.id])
}

export function annotationBlockReason(result){
  if(!result||judgmentScopeKey(result,0).startsWith('invalid:'))return '対象と入力版が確認できません。'
  if(result.freshness?.state==='stale'||result.validationState==='STALE')return '旧版の回答は判断を記録できません。'
  if(result.validationState==='INVALID'||result.status==='rejected'||result.state==='rejected')
    return '無効または却下された回答は判断を記録できません。'
  return ''
}

export function canAnnotateJudgment(result){
  return !annotationBlockReason(result)
}

// Session-only decisions never invoke providers, alter source, or approve a trace.
export function createAiDecisionSession(onChange=()=>{}){
  const drafts=new Map(), records=new Map(), proposals=new Map()
  let selected=null
  return {
    select(key){selected=key},
    selected(){return selected},
    draft(key){return drafts.get(key)||{decision:'',reason:''}},
    edit(key,value){drafts.set(key,{decision:value.decision,reason:value.reason});onChange()},
    record(key,result,claim){
      const draft=drafts.get(key)
      if(!draft||!['accept','reject','hold'].includes(draft.decision)||!text(draft.reason).trim())
        throw Error('判断と理由を入力してください。')
      if(key!==decisionKey(result,claim)||!canAnnotateJudgment(result)||!evidenceClaims(result).some(c=>c.id===claim.id))
        throw Error('この回答は判断を記録できません。')
      const record={key,decision:draft.decision,reason:draft.reason.trim(),claimId:claim.id,
        inputDigest:result.inputDigest,snapshotId:result.snapshotId,recordedAt:new Date().toISOString()}
      records.set(key,record);drafts.delete(key);onChange()
      return record
    },
    proposal(key){const p=proposals.get(key);return p?{...p}:null},
    createProposal(key,result,claim){
      if(key!==decisionKey(result,claim)||!canAnnotateJudgment(result))throw Error('対象主張を確認してください。')
      if(!proposals.has(key))proposals.set(key,{claimId:claim.id,inputDigest:result.inputDigest,
        snapshotId:result.snapshotId,text:claim.statement||'',state:'DRAFT'})
      onChange();return {...proposals.get(key)}
    },
    editProposal(key,value){const p=proposals.get(key);if(p){proposals.set(key,{...p,text:String(value).slice(0,4000)});onChange()}},
    recorded(key){return records.get(key)},
    exportState(){return {drafts:[...drafts].slice(-100),records:[...records].slice(-100),proposals:[...proposals].slice(-100)}},
    restoreState(state,allowedKey){
      const valid=(key)=>{try{return typeof key==='string'&&allowedKey(JSON.parse(key))}catch{return false}}
      for(const [name,store] of [['drafts',drafts],['records',records],['proposals',proposals]]){
        for(const pair of Array.isArray(state?.[name])?state[name].slice(-100):[]){
          if(!Array.isArray(pair)||!valid(pair[0])||!pair[1]||typeof pair[1]!=='object')continue
          const [key,value]=pair
          if(name==='drafts'&&(!['','accept','reject','hold'].includes(value.decision)||typeof value.reason!=='string'))continue
          if(name==='records'&&(!['accept','reject','hold'].includes(value.decision)||value.key!==key||typeof value.reason!=='string'))continue
          if(name==='proposals'&&(value.state!=='DRAFT'||typeof value.text!=='string'))continue
          store.set(key,{...value})
        }
      }
    },
    clear(){drafts.clear();records.clear();proposals.clear();selected=null}
  }
}

export function renderAiEvidenceComparison(doc,results,{session,onEvidence,onAsk}={}){
  const make=(tag,value)=>{const el=doc.createElement(tag);if(value!==undefined)el.textContent=value;return el}
  const root=make('section');root.setAttribute('aria-label','主張の根拠と反証の比較')
  root.append(make('strong','主張の根拠・反証比較'))
  root.append(make('p','引用の一致は意味的支持や承認を保証しません。回答の一致から独立性や正しさは確定しません。'))
  if(!results.length){root.append(make('p','比較する回答はありません。'));return root}
  let selection=null
  const body=make('div'), band=make('section')
  band.className='ai-decision-band'
  band.style.cssText='position:sticky;bottom:0;background:var(--panel);border-top:1px solid var(--line);padding:8px;z-index:1'
  band.setAttribute('aria-label','人間の判断')
  root.append(body)
  if(session)root.append(band)
  const groups=evidenceGroups(results), differs=compareJudgments(results).differs
  const comparisons=new Map(groups.map(group=>[group,compareJudgments(group.results).groups[0]]))
  // Index once per answer. Repeated citation scans make large claim sets
  // quadratic when users page through the comparison.
  const citationIndexes=new WeakMap()
  function citationIndex(result){
    if(citationIndexes.has(result))return citationIndexes.get(result)
    const anchors=new Map(), quotes=new Map(), findings=new WeakSet()
    for(const c of list(result.citations?.citations))if(c?.anchorId){
      if(!anchors.has(c.anchorId))anchors.set(c.anchorId,[])
      anchors.get(c.anchorId).push(c)
    }
    for(const f of list(result.findings))if(f&&typeof f==='object'){
      findings.add(f)
      if(!quotes.has(f.anchorId))quotes.set(f.anchorId,new Map())
      const byQuote=quotes.get(f.anchorId)
      byQuote.set(f.quote,(byQuote.get(f.quote)||0)+1)
    }
    const index={anchors,quotes,findings};citationIndexes.set(result,index);return index
  }
  // Bound the number of claim cards mounted at once. A large answer can
  // contain thousands of claims even when only one is being reviewed.
  const claimPageSize=40
  const claimCount=groups.reduce((count,group)=>count+group.alignments.length,0)
  let claimPage=0
  let alignmentIndex=0
  for(const group of groups)for(const [,entries] of group.alignments){
    for(const {answerIndex,claim} of entries){
      const result=group.results[answerIndex], key=decisionKey(result,claim)
      if(session&&key===session.selected()){
        selection={key,result,claim}
        claimPage=Math.floor(alignmentIndex/claimPageSize)
      }
    }
    alignmentIndex++
  }
  function sourceList(card,label,items,result){
    card.append(make('strong',label))
    if(!items.length){card.append(make('p',label==='反証'?'反証の提示なし・探索済みかは未確認':'根拠の提示なし'));return}
    const index=citationIndex(result)
    function appendItem(item){
      const position=located(item)?item.artifactId+' L'+item.span.startLine+'–'+item.span.endLine:''
      const value=typeof item==='string'?item:[item?.anchorId,position,item?.severity,item?.quote,item?.issue].filter(Boolean).join(' · ')
      card.append(make('p',value||'参照内容不明'))
      const sameAnchor=index.anchors.get(item?.anchorId)||[]
      const quoted=index.quotes.get(item?.anchorId)?.get(item?.quote)||0
      const citation=item&&typeof item==='object'&&item.quoteCheck==='exact_match'&&located(item)?{status:item.quoteCheck}:
        item&&typeof item==='object'&&index.findings.has(item)&&item.quoteCheck?
        {status:item.quoteCheck}:sameAnchor.length===1&&quoted===1?sameAnchor[0]:null
      const citationLabels={exact_match:'引用一致',quote_mismatch:'引用不一致',invalid_reference:'参照無効',
        out_of_scope:'対象範囲外',stale_version:'旧版',source_unavailable:'原文取得不可',
        source_digest_mismatch:'原文版不一致',malformed:'形式不正'}
      card.append(make('small','引用確認 · '+(citationLabels[citation?.status]||'未確認')+
        ' · 意味的支持は未審査 · 人間承認は別判断'))
      if(onEvidence&&located(item)&&result.freshness?.state!=='stale'){
        const jump=make('button','原文へ');jump.type='button'
        jump.onclick=()=>onEvidence({artifactId:item.artifactId,span:item.span},result)
        card.append(jump)
      }
    }
    let offset=0
    const more=make('button','参照をさらに表示');more.type='button'
    function page(){
      for(const item of items.slice(offset,offset+25))appendItem(item)
      offset+=25
      if(offset>=items.length){if(offset>25)more.remove()}
      else card.append(more)
    }
    more.onclick=page;page()
  }
  function renderBand(){
    band.replaceChildren(make('strong','人間の判断 · 外部送信なし'))
    if(!selection){band.append(make('p','主張を選択して判断と理由を記録します。このページのセッション内に保持します。'));return}
    const {key,result,claim}=selection, draft=session.draft(key)
    band.append(make('p',(result.modelId||'モデル不明')+' · '+claim.id))
    const select=make('select');select.setAttribute('aria-label','判断')
    for(const [value,label] of [['','選択してください'],['accept','採用候補'],['reject','却下'],['hold','保留']]){
      const option=make('option',label);option.value=value;select.append(option)
    }
    select.value=draft.decision
    const reason=make('textarea');reason.setAttribute('aria-label','判断理由');reason.value=draft.reason
    const save=make('button','セッションに記録');save.type='button'
    const status=make('p');status.setAttribute('role','status')
    const change=()=>{session.edit(key,{decision:select.value,reason:reason.value})
      save.disabled=!select.value||!reason.value.trim()}
    select.onchange=change;reason.oninput=change
    save.disabled=!draft.decision||!draft.reason.trim()
    save.onclick=()=>{
      const origin=doc.activeElement===save?save:null
      try{session.record(key,result,claim);status.textContent='判断をセッションに記録しました。外部送信や原本変更はありません。'
        save.disabled=true;renderBody(false)
        restoreDecisionFocus(origin,status,doc)
      }catch(error){status.textContent=error.message}
    }
    const proposal=session.proposal(key)
    const preview=make('button','選択主張の採用草稿を作成');preview.type='button'
    preview.onclick=()=>{session.createProposal(key,result,claim);renderBand()}
    band.append(select,reason,save,status,preview)
    if(proposal){
      const section=make('section'), original=make('p','選択主張 · '+(claim.statement||'不明'))
      const editor=make('textarea');editor.setAttribute('aria-label','採用草稿');editor.maxLength=4000;editor.value=proposal.text
      editor.oninput=()=>session.editProposal(key,editor.value)
      section.append(make('strong','採用草稿 · 原本未変更'),original,editor,
        make('p','対象版 · '+proposal.snapshotId+' · '+proposal.inputDigest))
      for(const ref of [...(claim.evidence||[]),...(claim.references||[])])
        if(typeof ref?.quote==='string')section.append(make('p','原文引用 · '+ref.quote))
      band.append(section)
    }
  }
  function renderBody(refreshBand=true){
    body.replaceChildren()
    function pageControls(){
      const nav=make('nav');nav.setAttribute('aria-label','主張のページ')
      const previous=make('button','前へ'),next=make('button','次へ')
      previous.type=next.type='button'
      previous.disabled=claimPage===0;next.disabled=(claimPage+1)*claimPageSize>=claimCount
      const move=delta=>{claimPage+=delta;renderBody();body.querySelector('nav button:not(:disabled)')?.focus({preventScroll:true})}
      previous.onclick=()=>move(-1);next.onclick=()=>move(1)
      nav.append(previous,make('span',` ${claimPage*claimPageSize+1}–${Math.min(claimCount,(claimPage+1)*claimPageSize)} / ${claimCount} `),next)
      return nav
    }
    if(claimCount>claimPageSize)body.append(pageControls())
    let alignmentOffset=0
    for(const group of groups){
      const start=alignmentOffset;alignmentOffset+=group.alignments.length
      const visible=group.alignments.slice(Math.max(0,claimPage*claimPageSize-start),
        Math.max(0,(claimPage+1)*claimPageSize-start))
      if(!visible.length)continue
      const comparison=comparisons.get(group)
      body.append(make('p',(group.results[0]?.sourceScopeDigest?
        '原文範囲 '+group.results[0].sourceScopeDigest+' · 実行入力の独立性は未確認':
        '入力 '+String(group.results[0]?.inputDigest||'不明'))+' · '+conclusionLabel[comparison.conclusion]))
      if(comparison.hasUnknown&&comparison.disagreement)body.append(make('p','未判定の回答も含まれます'))
      if(comparison.duplicateModels?.length)body.append(make('p','同一モデルの複数回答を含みます。独立性は未確認です。'))
      if(groups.length>1)body.append(make('p','入力版ごとに分離しています。条件差 · '+(differs.map(f=>scopeLabel[f]).join(' / ')||'不明')))
      for(const [alignment,entries] of visible){
        const section=make('section')
        section.append(make('strong',alignment==='summary'?'回答の結論':alignment.startsWith('anchor:')?'共通根拠による対応候補（意味は未確認）':alignment.startsWith('source:')?'同一参照位置の主張':
          alignment.startsWith('field:')?'対象 field · '+alignment.slice(6)+'（意味の対応は未確認）':'主張'))
        const grid=make('div');grid.className='ai-evidence-grid'
        grid.style.cssText='display:grid;grid-template-columns:repeat(auto-fit,minmax(min(220px,100%),1fr));gap:8px'
        for(const {answerIndex,claim} of entries){
          const result=group.results[answerIndex], card=make('article')
          card.append(make('strong',result.modelId||'モデル不明'),
            make('p',(verdictLabel[result.verdict]||'未判定')+' · '+(result.status||'回答状態不明')),
            make('small',[result.generatedAt,result.templateVersion].filter(Boolean).join(' · ')),
            make('p',claim.statement||'主張なし'))
          if(claim.field)card.append(make('small','主張 ID · '+claim.id))
          if(claim.field||claim.classification)
            card.append(make('p','対象 field · '+(claim.field||'不明')+' · 分類 '+(claim.classification||'不明')))
          if(claim.conditions.length)card.append(make('p','適用条件 · '+claim.conditions.map(String).join(' / ')))
          if(claim.id==='summary'&&Array.isArray(result.limitations)&&result.limitations.length)
            card.append(make('p','制約 · '+result.limitations.map(String).join(' / ')))
          sourceList(card,'根拠',claim.evidence,result)
          sourceList(card,'反証',claim.counterevidence,result)
          if(claim.references?.length)sourceList(card,'参照（支持・反証の役割は未判定）',claim.references,result)
          if(claim.unconfirmed?.length)sourceList(card,'未確認参照',claim.unconfirmed,result)
          if(session){
            const key=decisionKey(result,claim), recorded=session.recorded(key)
            if(recorded)card.append(make('p','記録済み · '+recorded.decision+' · '+recorded.reason))
            const choose=make('button','この主張を判断');choose.type='button'
            choose.disabled=!canAnnotateJudgment(result)
            if(choose.disabled)card.append(make('p',annotationBlockReason(result)))
            choose.onclick=()=>{selection={key,result,claim};session.select(key);renderBand();band.scrollIntoView?.({block:'nearest'})}
            card.append(choose)
          }
          if(onAsk&&canAnnotateJudgment(result)&&Array.isArray(result.targetRefs)){
            const ask=make('button','この主張に追加質問');ask.type='button'
            ask.onclick=()=>onAsk(result,claim)
            card.append(ask)
          }
          grid.append(card)
        }
        const present=new Set(entries.map(e=>e.answerIndex))
        for(const [index,result] of group.results.entries())if(!present.has(index)){
          const missing=make('article')
          missing.append(make('strong',result.modelId||'モデル不明'),make('p','対応する主張の提示なし'))
          grid.append(missing)
        }
        section.append(grid);body.append(section)
      }
    }
    if(claimCount>claimPageSize)body.append(pageControls())
    if(session&&refreshBand)renderBand()
  }
  renderBody()
  return root
}
