// HUX-06〜12 (#596): independent judgment axes, structured AI judgment, truth table,
// expected/actual sequence and verification matrix. Pure model + DOM-factory renderers.
// Nothing here merges states into an overall status or completes an expectation from RTL.
export const AXES={
  specDefinition:['defined','undefined','ambiguous','contradictory'],
  rtlCorrespondence:['present','absent','unchecked'],
  semanticMatch:['match','mismatch','indeterminate'],
  verificationPattern:['present','insufficient','not_created'],
  checker:['present','insufficient','unchecked'],
  executionState:['not_run','run'],
  result:['pass','fail','indeterminate'],
  evidenceFreshness:['current','stale'],
  humanApproval:['unreviewed','approved','rejected','on_hold']
}
const COLOR={pass:'green',match:'green',current:'green',approved:'green',
  fail:'red',mismatch:'red',contradictory:'red',rejected:'red',
  stale:'orange',ambiguous:'orange',undefined:'orange',insufficient:'orange',indeterminate:'orange',on_hold:'orange'}
const ICON={green:'✔',red:'✖',orange:'▲',gray:'－',purple:'◆',blue:'●'}
const AXIS_LABELS={
  defined:'定義済み',undefined:'未定義',ambiguous:'曖昧',contradictory:'矛盾',
  present:'対応あり',absent:'対応なし',unchecked:'未確認',match:'一致',mismatch:'不一致',
  indeterminate:'判定不能',insufficient:'不足',not_created:'未作成',not_run:'未実行',run:'実行済み',
  pass:'PASS',fail:'FAIL',current:'現行版',stale:'旧版',unreviewed:'未確認',approved:'承認',
  rejected:'却下',on_hold:'保留'
}
export const AXIS_NAMES={specDefinition:'仕様定義',rtlCorrespondence:'RTL対応',semanticMatch:'意味一致',
  verificationPattern:'検証パタン',checker:'Checker',executionState:'実行',result:'結果',
  evidenceFreshness:'証跡鮮度',humanApproval:'人間承認'}

export function axisCells(axes){
  const src=axes&&typeof axes==='object'?axes:{}
  const cells=Object.keys(AXES).map(name=>{
    const v=src[name]
    if(v===undefined||v===null)return {axis:name,value:null,text:'未確認',color:'gray',icon:ICON.gray}
    if(!AXES[name].includes(v))return {axis:name,value:null,text:'不正な値',color:'gray',icon:ICON.gray,invalid:true}
    const color=COLOR[v]||'gray'
    return {axis:name,value:v,text:AXIS_LABELS[v]||v,color,icon:ICON[color]}
  })
  const by=Object.fromEntries(cells.map(c=>[c.axis,c]))
  // not_run must never read as a verdict, and stale evidence must never read as green PASS
  if(by.executionState.value==='not_run'&&(by.result.value==='pass'||by.result.value==='fail'))
    Object.assign(by.result,{value:null,text:'未実行のため判定不可',color:'gray',icon:ICON.gray,invalid:true})
  if(by.result.value==='pass'&&by.evidenceFreshness.value==='stale')
    Object.assign(by.result,{text:'PASS（旧版証跡・無効）',color:'orange',icon:ICON.orange,invalid:true})
  else if((by.result.value==='pass'||by.result.value==='fail')&&
    (by.executionState.value!=='run'||by.evidenceFreshness.value!=='current'))
    Object.assign(by.result,{text:'実行または証跡の現行性を確認してください',color:'gray',icon:ICON.gray,invalid:true})
  return cells
}

const AI_FIELDS=['conclusion','reason','evidence','counterEvidence','unconfirmed','nextAction']
const AI_META=['rawAnswer','executedAt','targetRevision','source']
export function structuredJudgment(rec){
  const r=rec&&typeof rec==='object'?rec:{}
  const missing=[...AI_FIELDS,...AI_META].filter(f=>{
    const v=r[f];return v===undefined||v===null||v===''
  })
  const list=a=>Array.isArray(a)?a.map(String):[]
  return {
    color:'purple',icon:ICON.purple,badge:'AI判断（人間の確認待ち）',
    conclusion:String(r.conclusion??''),reason:String(r.reason??''),nextAction:String(r.nextAction??''),
    evidence:list(r.evidence),counterEvidence:list(r.counterEvidence),unconfirmed:list(r.unconfirmed),
    rawAnswer:String(r.rawAnswer??''),executedAt:String(r.executedAt??''),
    targetRevision:String(r.targetRevision??''),source:String(r.source??''),
    missing,complete:missing.length===0
  }
}

// rows: {id,inputs:{Full,RD,WR},spec,rtl,verdict,specRef,rtlRef,patternRef,aiJudgmentRef}
// verdict: match | review (要確認) | mismatch. Rows without a spec value stay spec_undefined.
export function truthTableView(rows,{problemOnly=false,selectedId=null}={}){
  const list=(Array.isArray(rows)?rows:[]).filter(r=>r&&typeof r==='object').map(r=>{
    const specUndefined=r.spec===undefined||r.spec===null||r.spec===''||r.spec==='未定義'
    const status=specUndefined?'spec_review':(r.verdict==='mismatch'?'mismatch':(r.verdict==='match'?'match':'review'))
    return {id:String(r.id??''),inputs:r.inputs&&typeof r.inputs==='object'?r.inputs:{},
      spec:specUndefined?'未定義':String(r.spec),rtl:String(r.rtl??''),status,problem:status!=='match',
      refs:{spec:r.specRef||null,rtl:r.rtlRef||null,pattern:r.patternRef||null,ai:r.aiJudgmentRef||null}}
  })
  const shown=problemOnly?list.filter(r=>r.problem):list
  const selected=shown.find(r=>r.id===selectedId)||null
  return {rows:shown,total:list.length,problemCount:list.filter(r=>r.problem).length,selected,
    detail:selected&&{id:selected.id,condition:Object.entries(selected.inputs).map(([k,v])=>k+'='+v).join(' '),
      specExpectation:selected.spec,rtlBehavior:selected.rtl,
      note:selected.status==='spec_review'?'仕様に期待動作が無いため仕様レビュー対象。RTLから期待を補完しない。':'',
      links:selected.refs}}
}

// signals: [{name,expected:[..],actual:[..],specRef,sampleAt}]
export function sequenceCompare(signals){
  return (Array.isArray(signals)?signals:[]).filter(s=>s&&typeof s==='object').map(s=>{
    const exp=Array.isArray(s.expected)?s.expected:null,act=Array.isArray(s.actual)?s.actual:[]
    const n=Math.max(exp?exp.length:0,act.length)
    const incompatible=(s.expectedDomain!==undefined||s.actualDomain!==undefined)&&
      (!s.expectedDomain||!s.actualDomain||s.expectedDomain!==s.actualDomain)
    const cycles=[]
    for(let i=0;i<n;i++){
      const e=exp&&i<exp.length?exp[i]:null,a=i<act.length?act[i]:null
      cycles.push({cycle:'C'+i,expected:e,actual:a,
        state:incompatible?'incompatible_domain':e===null?'no_expectation':(a===null?'not_measured':(e===a?'match':'mismatch'))})
    }
    return {name:String(s.name??''),specRef:s.specRef||null,sampleAt:s.sampleAt??null,incompatible,cycles,
      hasMismatch:cycles.some(c=>c.state==='mismatch')}
  })
}

const MATRIX_STATE={confirmed:['○','確認済み','green'],unconfirmed:['－','未確認','gray'],mismatch:['×','不一致','red'],
  investigate:['△','要調査','orange'],not_run:['未','未実行','gray'],undefined:['？','未定義','orange'],na:['/','対象外','gray']}
// rows: [{requirement,cells:{spec,rtl,vp,cp,result}}]; cell: state string or {state,compare:{...}}
export function verificationMatrix(rows,columns=['spec','rtl','vp','cp','result']){
  return (Array.isArray(rows)?rows:[]).filter(r=>r&&typeof r==='object').map(r=>({
    requirement:String(r.requirement??''),
    cells:columns.map(col=>{
      const raw=r.cells?.[col],state=typeof raw==='string'?raw:raw?.state
      const known=MATRIX_STATE[state]?state:'unconfirmed'
      const [mark,label,color]=MATRIX_STATE[known]
      const problem=['mismatch','investigate','undefined','not_run'].includes(known)
      return {column:col,state:known,mark,label,color,problem,
        compare:problem&&raw&&typeof raw==='object'&&raw.compare?raw.compare:null}
    })
  }))
}

export function renderJudgmentWorkbench(doc,{axes,aiJudgment,truthTable,sequence,matrix,onNavigate}={}){
  const make=(tag,text,cls)=>{const e=doc.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e}
  const root=make('section');root.setAttribute('aria-label','判断支援')
  if(axes!==undefined){
    const box=make('section',undefined,'hux-axes');box.setAttribute('aria-label','判断軸（総合ステータスなし）')
    for(const c of axisCells(axes)){
      const item=make('p',c.icon+' '+AXIS_NAMES[c.axis]+': '+c.text,'hux-axis hux-'+c.color);Object.assign(item.dataset,{axis:c.axis,color:c.color})
      box.append(item)
    }
    root.append(box)
  }
  if(aiJudgment!==undefined){
    const j=structuredJudgment(aiJudgment),box=make('section',undefined,'hux-ai hux-purple')
    box.setAttribute('aria-label','AI判断')
    box.append(make('strong',j.icon+' '+j.badge),make('p','結論: '+j.conclusion),make('p','理由: '+j.reason))
    for(const [label,items] of [['根拠',j.evidence],['反証',j.counterEvidence],['未確認',j.unconfirmed]]){
      box.append(make('p',label+(items.length?'':'：なし')))
      for(const i of items)box.append(make('small','・'+i))
    }
    box.append(make('p','次の作業: '+j.nextAction),
      make('small','実行 '+j.executedAt+' · revision '+j.targetRevision+' · 出所 '+j.source))
    const raw=make('details');raw.append(make('summary','回答原文を展開'),make('pre',j.rawAnswer))
    box.append(raw)
    if(!j.complete)box.append(make('p','欠落項目: '+j.missing.join(', '),'hux-orange'))
    root.append(box)
  }
  if(truthTable!==undefined){
    const box=make('section',undefined,'hux-truth')
    box.setAttribute('aria-label','真理値表')
    const controls=make('div'),body=make('div'),detail=make('section')
    const filter=make('button','問題のみ');filter.type='button'
    let problemOnly=!!truthTable.problemOnly,selectedId=truthTable.selectedId
    controls.append(filter);box.append(controls,body,detail)
    function draw(){
      const v=truthTableView(truthTable.rows,{problemOnly,selectedId})
      filter.setAttribute('aria-pressed',String(problemOnly))
      body.replaceChildren(make('strong','真理値表 · 問題 '+v.problemCount+'/'+v.total))
      detail.replaceChildren()
      for(const r of v.rows){
        const line=make('button',(r.problem?'▲ ':'✔ ')+r.id+' '+Object.entries(r.inputs).map(([k,x])=>k+'='+x).join(' ')+
          ' | 仕様 '+r.spec+' | RTL '+r.rtl+' | '+r.status,'hux-row')
        line.type='button';Object.assign(line.dataset,{row:r.id,status:r.status})
        line.setAttribute('aria-pressed',String(r.id===selectedId))
        line.onclick=()=>{selectedId=r.id;draw()};body.append(line)
      }
      if(!v.detail)return
      detail.append(make('p','選択条件 '+v.detail.condition+' · 仕様 '+v.detail.specExpectation+' · RTL '+v.detail.rtlBehavior))
      if(v.detail.note)detail.append(make('p',v.detail.note))
      for(const [k,ref] of Object.entries(v.detail.links)){
        const l=make(ref&&onNavigate?'button':'small',k+': '+(ref?JSON.stringify(ref):'リンクなし'))
        if(ref&&onNavigate){l.type='button';l.onclick=()=>onNavigate({kind:k,ref})}
        detail.append(l)
      }
    }
    filter.onclick=()=>{problemOnly=!problemOnly;draw()};draw()
    root.append(box)
  }
  if(sequence!==undefined){
    const box=make('section',undefined,'hux-seq');box.setAttribute('aria-label','動作順序')
    for(const s of sequenceCompare(sequence)){
      box.append(make('strong',s.name+(s.hasMismatch?' ✖ 不一致あり':'')))
      if(s.incompatible)box.append(make('p','クロック領域が異なるため比較できません。','hux-orange'))
      for(const c of s.cycles)box.append(make('small',c.cycle+' 期待 '+c.expected+' 実測 '+c.actual+(c.state==='mismatch'?' ✖不一致':''),
        'hux-cycle hux-'+c.state))
      box.append(make('small',s.specRef?'根拠仕様 '+JSON.stringify(s.specRef)+' · サンプリング '+(s.sampleAt??'未記録'):'根拠仕様リンクなし'))
    }
    root.append(box)
  }
  if(matrix!==undefined){
    const box=make('section',undefined,'hux-matrix');box.setAttribute('aria-label','検証マトリクス')
    for(const r of verificationMatrix(matrix)){
      box.append(make('strong',r.requirement))
      for(const c of r.cells){
        const cell=make(c.compare?'button':'span',c.mark+' '+c.column+' '+c.label,'hux-cell hux-'+c.color)
        cell.dataset.state=c.state
        if(c.compare)cell.onclick=()=>onNavigate&&onNavigate(c.compare)
        box.append(cell)
      }
    }
    root.append(box)
  }
  return root
}
