import {compareEvidenceRuns,assessRetestConditions,displayEvidenceValue,renderEvidenceAudit} from '../verification-plan/result-evidence-audit.mjs'

// Local planning draft only. No execution, approval, or server writes.
export function retestItemKey(item){
  return item.obligationId?'obligation:'+item.profileId+':'+item.obligationId:
    'unresolved:'+item.profileId+':'+item.unresolvedId+':'+item.reason
}

export function checkImpactPage(page,snapshot,baseline,start,total=null){
  if(!page?.baselineSnapshotId||page.snapshotId!==snapshot.snapshotId||
     page.profileId!==snapshot.profileId||(baseline&&page.baselineSnapshotId!==baseline)||
     page.start!==start||!Number.isSafeInteger(page.total)||page.total<start||
     (total!==null&&page.total!==total)||!Array.isArray(page.items)||
     page.items.length!==Math.min(100,page.total-start)||
     page.next!==(start+100<page.total?start+100:null)||
     page.items.some(item=>!item||item.profileId!=null&&item.profileId!==snapshot.profileId))
    throw Error('比較版、プロファイルまたは取得範囲が一致しません。再読込してください。')
}

export function createRetestDraftState({maxItems=5000,maxBytes=8*1024*1024}={}){
  let identity=null,total=0,bytes=0,limited=false
  const items=new Map(), pages=new Map()
  let context={seed:'',stimulus:'',checker:'',configuration:''}
  return {
    accept(page){
      const key=page.baselineSnapshotId+'/'+page.snapshotId
      if(identity!==key){
        identity=key;items.clear();pages.clear();bytes=0;limited=false
        context={seed:'',stimulus:'',checker:'',configuration:''}
      }
      total=page.total
      // Page metadata is bounded too, even if a malformed response repeats
      // the same IDs at many offsets.
      if(!pages.has(page.start)&&pages.size>=Math.max(1,maxItems)){
        limited=true;return
      }
      let accepted=0
      for(const item of page.items){
        const id=retestItemKey(item)
        if(!items.has(id)){
          if(limited)break
          // Account for retained JSON and bookkeeping conservatively. The
          // response itself remains bounded by the server's page size.
          const cost=JSON.stringify(item).length*2+256
          if(items.size>=maxItems||bytes+cost>maxBytes){limited=true;break}
          const copy=item.targets?{...item,targets:item.targets.slice(),checkpoints:[...(item.checkpoints||[])]}:item
          items.set(id,{item:copy,include:true,reason:'',variants:[],priority:'unassigned',priorityReason:''});bytes+=cost
        }
        accepted++
      }
      if(accepted)pages.set(page.start,Math.max(pages.get(page.start)||0,accepted))
    },
    edit(key,include,reason){
      const entry=items.get(key)
      if(!entry?.item.obligationId)return false
      const next=String(reason).slice(0,4000), delta=(next.length-entry.reason.length)*2
      if(bytes+delta>maxBytes){limited=true;return false}
      bytes+=delta;entry.include=!!include;entry.reason=next
      return true
    },
    get(key){return items.get(key)},
    *pendingLinks(){
      for(const {item} of items.values())
        if(item.obligationId&&(item.targetCount>item.targets?.length||item.reasonCount>item.reasons?.length))yield item
    },
    appendLinks(item,page,origins=false){
      const total=origins?item.reasonCount:item.targetCount
      const loaded=origins?item.reasons.length:item.targets.length
      if(items.get(retestItemKey(item))?.item!==item||page.baselineSnapshotId+'/'+page.snapshotId!==identity||
        page.profileId!==item.profileId||page.target!==item.obligationId||
        page.total!==total-20||page.start!==loaded-20||
        !Array.isArray(page.items)||page.items.length!==Math.min(50,page.total-page.start)||
        !page.items.length||page.items.some(t=>origins?typeof t?.root!=='string'||!t.root:!t?.patternId||!t.checkpointId))
        throw Error('関連先の比較版または取得範囲が一致しません。')
      const cost=JSON.stringify(page.items).length*6+page.items.length*128
      if(bytes+cost>maxBytes){limited=true;return false}
      bytes+=cost
      if(origins){
        item.reasons=item.reasons.concat(page.items.map(t=>t.root))
        item.detailsTruncated=item.reasonCount!==item.reasons.length||item.targetCount!==item.targets.length
        return true
      }
      item.targets.push(...page.items)
      item.checkpoints.push(...page.items.map(t=>t.patternId+':'+t.checkpointId))
      item.patternIds=[...new Set([...item.patternIds,...page.items.map(t=>t.patternId)])]
      if(item.targets.length===item.targetCount){
        item.patternIds=[...new Set(item.targets.map(t=>t.patternId))].sort()
        item.checkpoints=item.targets.map(t=>t.patternId+':'+t.checkpointId).sort()
        item.detailsTruncated=item.reasonCount!==item.reasons?.length
      }
      return true
    },
    setPriority(key,priority,reason){
      const entry=items.get(key)
      if(!entry?.item.obligationId||!['unassigned','high','normal','low'].includes(priority))return false
      const next=String(reason).slice(0,4000), delta=(next.length-entry.priorityReason.length)*2
      if(bytes+delta>maxBytes){limited=true;return false}
      bytes+=delta;entry.priority=priority;entry.priorityReason=next;return true
    },
    setVariants(key,values){
      const entry=items.get(key)
      if(!entry?.item.obligationId||!Array.isArray(values)||values.length>8)return false
      const fields=['configuration','seed','stimulus','checker']
      const variants=values.map(value=>Object.fromEntries(fields.map(field=>
        [field,String(value[field]||'').slice(0,4000)])))
      const size=value=>value.length?JSON.stringify(value).length*2+128:0
      const delta=size(variants)-size(entry.variants)
      if(bytes+delta>maxBytes){limited=true;return false}
      bytes+=delta;entry.variants=variants;return true
    },
    setContext(key,value){if(key in context)context[key]=String(value).slice(0,4000)},
    get context(){return {...context}},
    get total(){return total},
    get loaded(){return items.size},
    get complete(){return !!identity&&items.size===total},
    get limited(){return limited},
    get identity(){return identity},
    hasPage(start){return pages.get(start)===Math.min(100,total-start)},
    missingRanges(){
      const ranges=[], ordered=[...pages].sort((a,b)=>a[0]-b[0])
      let cursor=0
      for(const [start,count] of ordered){
        if(start>cursor)ranges.push({start:cursor,endExclusive:start})
        cursor=Math.max(cursor,start+count)
      }
      if(cursor<total)ranges.push({start:cursor,endExclusive:total})
      return ranges
    },
    export(){
      if(!identity)throw Error('比較結果がありません。')
      const [baselineSnapshotId,snapshotId]=identity.split('/')
      const included=[],excluded=[],unresolved=[],plans=[]
      for(const {item,include,reason,variants,priority,priorityReason} of items.values()){
        if(!item.obligationId){unresolved.push(item);continue}
        if(include){
          if(priority!=='unassigned'&&!priorityReason.trim())throw Error(item.obligationId+' の優先度の理由が必要です。')
          included.push(item)
          const seen=new Set()
          for(const variant of variants.length?variants:[{}]){
            const conditions=Object.fromEntries(Object.keys(context).map(key=>
              [key,variant[key]?.trim()||context[key].trim()]))
            const configuration=conditions.configuration
            if(variants.length&&!configuration)throw Error(item.obligationId+' の構成を指定してください。')
            if(variants.length&&seen.has(configuration))throw Error(item.obligationId+' の構成が重複しています。')
            seen.add(configuration)
            plans.push({obligationId:item.obligationId,profileId:item.profileId,conditions,
              priority,priorityReason:priorityReason.trim()})
          }
        }
        else{
          if(!reason.trim())throw Error(item.obligationId+' の除外理由が必要です。')
          excluded.push({...item,exclusionReason:reason.trim()})
        }
      }
      const detailsComplete=[...included,...excluded].every(item=>
        !item.detailsTruncated&&!(item.targetCount>(item.targets?.length??0)))
      return {format:'sael-retest-preview-v1',state:'draft',baselineSnapshotId,snapshotId,
        allPagesLoaded:this.complete,detailsComplete,impactCompleteness:'not_established',
        scopeComplete:false,loadedCount:items.size,totalCount:total,
        limitReached:limited,missingRanges:this.missingRanges(),
        context:{...context},included,excluded,unresolved,plans,
        execution:'not_requested',approval:'not_applied'}
    }
  }
}

export function retestEvidenceComparison(before,after,profileId){
  const warnings=[]
  for(const [side,item] of [['変更前',before],['変更後',after]]){
    if(!item){warnings.push(side+'の記録が未選択です。');continue}
    if(!profileId||item.profileId!==profileId)warnings.push(side+'のプロファイルが対象と一致しません。')
    if(item.freshness!=='current'||item.provenance==='synthetic')
      warnings.push(side+'の記録はこの版の有効な証跡として扱えません。')
    if(item.commandCheck!=='matched')warnings.push(side+'の実行コマンドが未照合です。')
    if(!item.manifest?.inputs||!Object.keys(item.manifest.inputs).length)warnings.push(side+'の入力版が未記録です。')
    if(item.status==='pass'&&item.resultAudit?.status!=='VERIFIED')
      warnings.push(side+'の PASS は比較件数や判定根拠の確認が必要です。')
    if(item.warnings?.includes('contradictory_run_verdicts'))warnings.push(side+'の同一 Run 内で結果が矛盾しています。')
  }
  if(!before||!after)return {warnings,rows:[]}
  if(before.runId===after.runId)warnings.push('同じ Run ID です。変更後の再実行は確認できません。')
  const rows=compareEvidenceRuns(before,after)
  const conditions=assessRetestConditions(before,after)
  if(conditions.differences.length)warnings.push('再現条件の相違: '+conditions.differences.join(', '))
  if(conditions.missing.length)warnings.push('再現条件の未記録: '+conditions.missing.join(', '))
  const seed=rows.find(r=>r.key==='seed')
  if(seed?.state!=='same')warnings.push(seed?.state==='changed'?'Seed が異なります。':'Seed を照合できません。')
  return {warnings,rows,conditions}
}

function checkpointHistory(host,target,draft,profileId,request,session,signal,add){
  const grid=add('div','',host)
  grid.style.cssText='display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px'
  const comparison=add('section','',host),choices=[null,null],markers=[]
  comparison.className='retest-record-comparison'
  comparison.setAttribute('aria-label','変更前後の実行条件比較')
  const render=()=>{
    comparison.replaceChildren()
    const [a,b]=choices
    for(const [i,marker] of markers.entries()){
      const selected=choices[i]
      marker.textContent=selected?'選択中 · '+selected.runId+' / '+selected.recordId+' · '+selected.status:'未選択'
    }
    if(!a||!b){
      add('p','変更前と変更後から1件ずつ選ぶと、実行条件と入力版を照合できます。',comparison)
      return
    }
    const {warnings,rows,conditions}=retestEvidenceComparison(a,b,profileId)
    add('strong','実行条件の照合 · 対象 profile '+profileId,comparison)
    add('p','変更後の PASS だけでは義務の充足や全影響の解消は判断できません。',comparison)
    add('p','再現条件: '+({matched:'記録上は一致',different:'相違あり',unknown:'照合不足'}[conditions.state]),comparison)
    if(warnings.length){
      const list=add('ul','',comparison)
      for(const text of warnings)add('li',text,list)
    }
    const table=add('table','',comparison),head=add('tr','',table)
    for(const title of ['項目','変更前 · '+a.runId,'変更後 · '+b.runId,'照合'])add('th',title,head)
    for(const [key,left,right] of [['記録結果',a.status,b.status],['証跡状態',a.freshness,b.freshness],
      ['コマンド照合',a.commandCheck,b.commandCheck],['記録理由',a.reason,b.reason]]){
      const tr=add('tr','',table)
      for(const v of [key,left,right,'個別記録'])add('td',displayEvidenceValue(v),tr)
    }
    const absent=[],changed=[],partial=[],same=[]
    for(const row of rows){
      if(row.left==null&&row.right==null)absent.push(row.key)
      else if(row.state==='changed')changed.push(row)
      else if(row.state==='unknown')partial.push(row)
      else same.push(row)
    }
    const values=[...changed,...partial,...same],body=add('tbody','',table)
    const pager=add('div','',comparison)
    function renderPage(start){
      body.replaceChildren();pager.replaceChildren()
      for(const row of values.slice(start,start+25)){
        const tr=add('tr','',body)
        tr.dataset.comparison=row.state
        for(const value of [row.key,row.left,row.right,{same:'一致',changed:'変更',unknown:'不明'}[row.state]])
          add('td',displayEvidenceValue(value),tr)
      }
      if(values.length<=25)return
      const prev=add('button','前の25項目',pager)
      add('span',(start+1)+'–'+Math.min(values.length,start+25)+' / '+values.length,pager)
      const next=add('button','次の25項目',pager)
      prev.type=next.type='button'
      prev.disabled=start===0;next.disabled=start+25>=values.length
      prev.onclick=()=>renderPage(start-25);next.onclick=()=>renderPage(start+25)
    }
    renderPage(0)
    if(absent.length){
      const omitted=add('details','',comparison)
      add('summary','両方とも未記録 · '+absent.length+' 項目（照合不能）',omitted)
      add('p',absent.join(' / '),omitted)
    }
  }
  for(const [side,[label,version]] of [['変更前',draft.baselineSnapshotId],['変更後',draft.snapshotId]].entries()){
    const pane=add('section','',grid)
    add('strong',label+' · '+version.slice(0,12),pane)
    markers.push(add('p','',pane))
    const body=add('div','',pane)
    async function read(start){
      body.replaceChildren()
      const status=add('p','記録を取得中…',body)
      try{
        const query=new URLSearchParams({checkpoint:target.checkpointId,start:String(start),size:'5'})
        const response=await request('/api/browse/'+encodeURIComponent(version)+'/checkpoint-evidence/'+
          encodeURIComponent(target.patternId)+'?'+query,{signal,headers:{'X-SAEL-Session':session||''}})
        if(!response.ok)throw Error(response.status===409?'比較版を再取得してください。':
          response.status===404?'この版では対象を確認できません。':'証跡を取得できません。')
        const data=await response.json()
        if(signal.aborted)return
        status.textContent='全 '+data.total+' 件 · この版で有効な記録 '+data.currentCount+' 件 · '+data.auditState
        if(data.conflictCount)add('p','PASS / FAIL が矛盾する Run '+data.conflictCount+' 件',body)
        for(const item of data.items){
          const choice=add('button',label+'を選択 · '+item.runId+' / '+item.recordId+' · '+item.status,body)
          choice.type='button'
          choice.setAttribute('aria-pressed',String(choices[side]?.recordId===item.recordId))
          choice.onclick=()=>{
            const chosen=choices[side]?.recordId===item.recordId
            choices[side]=chosen?null:item
            for(const button of body.querySelectorAll('button[aria-pressed]'))
              button.setAttribute('aria-pressed',String(!chosen&&button===choice))
            render()
          }
          const detail=add('details','',body)
          add('summary',[item.runId,item.status,item.freshness,item.provenance].join(' · '),detail)
          add('p',item.reason||'理由未記録',detail)
          add('p','コマンド照合 · '+item.commandCheck,detail)
          if(item.resultAudit?.reasons?.length)add('p','要確認 · '+item.resultAudit.reasons.join(' / '),detail)
          if(item.artifactId&&item.span)add('p',item.artifactId+' L'+item.span.startLine+'–'+item.span.endLine,detail)
          detail.ontoggle=()=>{
            if(detail.open&&!detail.querySelector('ul'))detail.append(renderEvidenceAudit(item))
          }
        }
        for(const [text,pos] of [['前の5件',start-5],['次の5件',start+5]]){
          if(pos<0||pos>=data.total)continue
          const button=add('button',text,body)
          button.type='button';button.onclick=()=>read(pos)
        }
      }catch(error){
        if(signal.aborted)return
        status.textContent=error.message
        const retry=add('button','再取得',body);retry.type='button';retry.onclick=()=>read(start)
      }
    }
    read(0)
  }
  render()
}

export function createRetestDraftPanel({snapshot,request}){
  const state=createRetestDraftState(), root=document.createElement('section')
  root.className='retest-draft'
  root.hidden=true
  root.setAttribute('aria-label','再検証計画のローカル下書き')
  root.innerHTML='<strong>再検証計画の下書き</strong><p>候補を確認し、除外する場合は理由を記入してください。実行と承認は行いません。</p>'+
    '<p data-count role="status"></p><p data-missing></p><button type="button" data-collect>上限まで候補を取得</button> '+
    '<button type="button" data-links>取得済み義務の関連先・変更元を補完</button>'+
    '<button type="button" data-export>JSON を保存</button>'+
    '<button type="button" data-preview>再検証範囲を確認</button>'+
    '<button type="button" data-stop hidden>取得を中断</button><section data-scope hidden></section>'+
    '<details><summary>再現条件を記入</summary><div data-context></div></details>'+
    '<p data-message role="status"></p>'
  const $=name=>root.querySelector('[data-'+name+']')
  const fields={seed:'Seed',stimulus:'刺激・再現条件',checker:'Checker 参照',configuration:'構成・実行条件'}
  for(const [key,label] of Object.entries(fields)){
    const wrapper=document.createElement('label'), input=document.createElement('input')
    input.maxLength=4000;input.oninput=()=>state.setContext(key,input.value)
    wrapper.append(document.createTextNode(label+' '),input);$('context').append(wrapper)
    input.dataset.field=key
  }
  let controller=null,historyRequest=null,searchTimer
  $('stop').onclick=()=>{
    controller?.abort()
    $('message').textContent='取得を中断しました。取得済みの候補と編集内容を保持しています。'
  }
  $('preview').onclick=()=>{
    clearTimeout(searchTimer)
    historyRequest?.abort()
    const area=$('scope')
    area.replaceChildren();area.hidden=false
    let draft
    try{draft=state.export()}catch(error){area.textContent=error.message;return}
    const add=(tag,text,parent=area)=>{
      const el=document.createElement(tag);el.textContent=text;parent.append(el);return el
    }
    add('strong','実行前の確認 · 未承認・未実行')
    add('p','対象義務 '+draft.included.length+' · 構成別計画 '+draft.plans.length+
      ' · 除外候補 '+draft.excluded.length+' · 未解決 '+draft.unresolved.length+
      ' · 未取得 '+(draft.totalCount-draft.loadedCount)+' · 影響探索の完全性は未確認')
    if(!draft.detailsComplete)add('p','一部の影響元またはチェックポイントが省略されています。')
    const index=new Map(draft.included.map(item=>[retestItemKey(item),item]))
    const filter=add('select','')
    filter.setAttribute('aria-label','再検証範囲の区分')
    for(const [key,name] of [['plans','対象'],['excluded','除外候補'],['unresolved','未解決']])
      filter.add(new Option(name+' ('+draft[key].length+')',key))
    const query=add('input',''),priority=add('select',''),summary=add('p','')
    query.type='search';query.maxLength=160
    query.placeholder='要求・義務・変更元・パタン・CP'
    query.setAttribute('aria-label','取得済みの再検証候補を検索')
    priority.setAttribute('aria-label','計画の優先度')
    for(const [value,label] of [['','全優先度'],['high','高'],['normal','通常'],['low','低'],['unassigned','未指定']])
      priority.add(new Option(label,value))
    summary.setAttribute('role','status')
    const terms=new WeakMap()
    function searchText(item){
      if(!terms.has(item)){
        const text=[item.requirementId,item.obligationId,item.unresolvedId,item.reason,item.exclusionReason,
          ...(item.reasons||[]),...(item.patternIds||[]),...(item.checkpoints||[]),
          ...(item.targets||[]).map(t=>t.patternId+' '+t.checkpointId)]
        terms.set(item,text.join(' ').toLowerCase())
      }
      return terms.get(item)
    }
    const prev=add('button','前へ'),count=add('span',''),next=add('button','次へ'),list=add('div','')
    prev.type=next.type='button'
    let offset=0,rows=[]
    function applyFilter(){
      clearTimeout(searchTimer)
      const source=draft[filter.value],needle=query.value.trim().toLowerCase()
      priority.disabled=filter.value!=='plans'
      const rank=priority.disabled?'':priority.value
      rows=source.filter(row=>(!rank||rank===row.priority)&&
        (!needle||searchText(index.get(retestItemKey(row))||row).includes(needle)))
      summary.textContent='取得済みの区分内で '+rows.length+' / '+source.length+' 件一致'+
        (!draft.allPagesLoaded||!draft.detailsComplete?' · 未取得・省略部分は検索対象外':'')+
        ' · 絞り込みは保存内容に影響しません。'
      offset=0;draw()
    }
    function pagedDetails(section,label,items,name,render){
      const needle=query.value.trim().toLowerCase()
      const matches=needle?items.filter(item=>name(item).toLowerCase().includes(needle)):[]
      const toggle=add('button','一致分のみ',section),back=add('button','前へ',section)
      const position=add('span','',section),forward=add('button','次へ',section)
      const body=add('div','',section)
      toggle.type=back.type=forward.type='button'
      toggle.hidden=!matches.length||matches.length===items.length
      let filtered=!toggle.hidden,start=0
      function page(){
        const values=filtered?matches:items,end=Math.min(values.length,start+20)
        position.textContent=' '+label+' '+(start+1)+'–'+end+' / '+values.length+
          (filtered?'（取得済み '+items.length+' 件）':'')+' '
        toggle.textContent=filtered?'全件表示':'一致分のみ'
        back.hidden=forward.hidden=values.length<=20
        back.disabled=start===0;forward.disabled=end===values.length
        body.replaceChildren()
        render(body,values.slice(start,end))
      }
      toggle.onclick=()=>{filtered=!filtered;start=0;page()}
      back.onclick=()=>{start-=20;page()}
      forward.onclick=()=>{start+=20;page()}
      page()
    }
    function draw(){
      historyRequest?.abort()
      list.replaceChildren();prev.disabled=!offset;next.disabled=offset+25>=rows.length
      count.textContent=rows.length?' '+(offset+1)+'–'+Math.min(offset+25,rows.length)+' / '+rows.length+' ':' 0 件 '
      for(const row of rows.slice(offset,offset+25)){
        const item=index.get(retestItemKey(row))||row
        const section=add('details','',list)
        add('summary',[item.requirementId,item.obligationId||item.unresolvedId,row.priority,
          row.conditions?.configuration,row.reason||row.exclusionReason].filter(Boolean).join(' · '),section)
        if(!item.obligationId)continue
        const content=add('div','',section)
        let localRequest
        section.ontoggle=()=>{
          if(!section.open){localRequest?.abort();content.replaceChildren();return}
          if(content.childElementCount)return
          if(item.reasons?.length)pagedDetails(content,'影響元',item.reasons,String,
            (body,values)=>add('p',values.join(' / '),body))
          else add('p','影響元 · 未確認',content)
          if(!item.targets?.length){add('p','パタン / チェックポイント · 未特定',content);return}
          const output=document.createElement('div')
          pagedDetails(content,'関連先',item.targets,t=>t.patternId+':'+t.checkpointId,(body,values)=>{
            localRequest?.abort()
            for(const target of values){
            const name=target.patternId+' / '+target.checkpointId
            const button=add('button',name+' · 新旧証跡',body)
            button.type='button'
            button.onclick=()=>{
              historyRequest?.abort()
              const owner=localRequest=historyRequest=new AbortController()
              output.replaceChildren()
              owner.signal.addEventListener('abort',()=>output.replaceChildren(),{once:true})
              add('p',name+' · 各版の登録記録です。再実行の有無と影響の解消は別途確認してください。',output)
              checkpointHistory(output,target,draft,item.profileId,request,snapshot.session,owner.signal,add)
            }
            }
          })
          content.append(output)
        }
        if(item.detailsTruncated||item.targetCount>(item.targets?.length??0))add('p','詳細の一部を省略',section)
        if(row.priorityReason)add('p','優先度の理由 · '+row.priorityReason,section)
        if(row.conditions)for(const [key,label] of Object.entries(fields))
          add('p',label+' · '+(row.conditions[key]||'未指定'),section)
      }
    }
    prev.onclick=()=>{offset-=25;draw()};next.onclick=()=>{offset+=25;draw()}
    filter.onchange=priority.onchange=applyFilter
    query.oninput=event=>{
      clearTimeout(searchTimer)
      if(!event.isComposing)searchTimer=setTimeout(applyFilter,120)
    }
    query.oncompositionend=()=>{clearTimeout(searchTimer);searchTimer=setTimeout(applyFilter,120)}
    applyFilter()
  }
  function invalidate(){clearTimeout(searchTimer);historyRequest?.abort();historyRequest=null;$('scope').hidden=true;$('scope').replaceChildren()}
  root.addEventListener('input',event=>{if($('context').contains(event.target))invalidate()})
  function update(){
    invalidate()
    $('stop').hidden=!controller
    $('preview').disabled=!state.loaded||!!controller
    $('count').textContent='取得 '+state.loaded+' / '+state.total+' 件 · '+
      (state.complete?'全候補を取得済み':state.limited?'保持上限に到達 · 未取得範囲あり':'未取得範囲あり')
    const missing=state.missingRanges()
    $('missing').textContent=missing.length?'未取得の候補番号 '+missing.slice(0,8)
      .map(r=>(r.start+1)+'–'+r.endExclusive).join('、')+(missing.length>8?' ほか':''):''
    $('collect').disabled=state.complete||state.limited||!!controller
    $('links').disabled=!!controller||state.pendingLinks().next().done
    $('export').disabled=!state.loaded||!!controller
  }
  function hide(){invalidate();root.hidden=true;controller?.abort();controller=null}
  function show(page){
    const previous=state.identity
    state.accept(page)
    if(previous!==state.identity){
      controller?.abort();controller=null
      for(const input of root.querySelectorAll('[data-field]'))input.value=state.context[input.dataset.field]
      $('message').textContent=''
    }
    root.hidden=false;update()
  }
  function row(item){
    if(!item.obligationId)return null
    const key=retestItemKey(item), entry=state.get(key)
    if(!entry){
      const note=document.createElement('small')
      note.textContent='保持上限のため下書き対象に追加できません。'
      return note
    }
    const box=document.createElement('div'), label=document.createElement('label')
    const check=document.createElement('input'), reason=document.createElement('input')
    check.type='checkbox';check.checked=entry.include
    reason.placeholder='除外理由';reason.maxLength=4000;reason.value=entry.reason
    reason.setAttribute('aria-label',item.obligationId+' の除外理由')
    reason.hidden=entry.include
    label.append(check,document.createTextNode(' '+item.obligationId+' を計画候補に含める'))
    const save=()=>{
      if(!state.edit(key,check.checked,reason.value)){
        check.checked=entry.include;reason.value=entry.reason
        $('message').textContent='下書きの保持上限に到達しました。'
      }
      reason.hidden=check.checked;update()
    }
    check.onchange=save;reason.oninput=save
    box.append(label,reason)
    const details=document.createElement('details'), summary=document.createElement('summary')
    summary.textContent='優先度・構成別の再現条件'
    details.append(summary)
    let initialized=false
    details.ontoggle=()=>{
      if(!details.open||initialized)return
      initialized=true
      const note=document.createElement('p'), list=document.createElement('div')
      note.textContent='構成別候補を追加すると共通条件の候補を置き換えます。空欄は共通条件を使用します。'
      const priorityLabel=document.createElement('label'), priority=document.createElement('select')
      const whyLabel=document.createElement('label'), why=document.createElement('input')
      for(const [value,text] of [['unassigned','未指定'],['high','高'],['normal','通常'],['low','低']])
        priority.add(new Option(text,value))
      priority.value=entry.priority;why.value=entry.priorityReason;why.maxLength=4000
      priorityLabel.append(document.createTextNode('優先度 '),priority)
      whyLabel.append(document.createTextNode('優先度の理由 '),why)
      const savePriority=()=>{
        if(!state.setPriority(key,priority.value,why.value)){
          priority.value=entry.priority;why.value=entry.priorityReason
          $('message').textContent='下書きの保持上限に到達しました。'
        }
        update()
      }
      priority.onchange=savePriority;why.oninput=savePriority
      const add=document.createElement('button')
      add.type='button';add.textContent='構成別候補を追加'
      const drawVariants=()=>{
        list.replaceChildren()
        add.disabled=entry.variants.length>=8
        entry.variants.forEach((variant,index)=>{
          const group=document.createElement('fieldset'), legend=document.createElement('legend')
          legend.textContent='候補 '+(index+1);group.append(legend)
          for(const [field,text] of Object.entries(fields)){
            const label=document.createElement('label'), input=document.createElement('input')
            input.maxLength=4000;input.value=variant[field]
            label.append(document.createTextNode(text+' '),input);group.append(label)
            input.oninput=()=>{
              const next=entry.variants.map(v=>({...v}))
              next[index][field]=input.value
              if(!state.setVariants(key,next)){
                input.value=entry.variants[index][field]
                $('message').textContent='下書きの保持上限に到達しました。'
              }
              update()
            }
          }
          const remove=document.createElement('button')
          remove.type='button';remove.textContent='この構成を削除'
          remove.onclick=()=>{
            state.setVariants(key,entry.variants.filter((_,i)=>i!==index));drawVariants();update()
          }
          group.append(remove);list.append(group)
        })
      }
      add.onclick=()=>{
        if(state.setVariants(key,[...entry.variants,{}]))drawVariants()
        else $('message').textContent='下書きの保持上限に到達しました。'
        update()
      }
      details.append(priorityLabel,whyLabel,note,list,add);drawVariants()
    }
    box.append(details)
    return box
  }
  $('links').onclick=async()=>{
    if(controller)return
    const active=controller=new AbortController(),identity=state.identity
    const [baseline,snapshotId]=identity.split('/')
    update()
    try{
      for(const item of state.pendingLinks()){
        while(item.targets.length<item.targetCount||item.reasons.length<item.reasonCount){
          const origins=item.targets.length===item.targetCount
          const loaded=origins?item.reasons.length:item.targets.length
          $('message').textContent=item.obligationId+(origins?' · 変更元 ':' · 関連先 ')+loaded+' / '+(origins?item.reasonCount:item.targetCount)
          const query=new URLSearchParams({snapshot:snapshotId,baseline,view:origins?'retest-origins':'retest-links',
            target:item.obligationId,start:String(loaded-20)})
          const response=await request('/api/v1/change-impact?'+query,{
            signal:active.signal,headers:{'X-SAEL-Session':snapshot.session||''}})
          if(!response.ok)throw Error('関連先の取得に失敗しました。途中から再開できます。')
          const page=await response.json()
          if(active.signal.aborted||state.identity!==identity)return
          if(!state.appendLinks(item,page,origins))throw Error('保持上限のため詳細の取得を中断しました。')
        }
      }
      $('message').textContent='取得済み義務の関連先と変更元を下書きに反映しました。'
    }catch(error){if(!active.signal.aborted)$('message').textContent=error.message}
    finally{if(controller===active){controller=null;update()}}
  }
  $('collect').onclick=async()=>{
    if(controller)return
    const active=controller=new AbortController(), identity=state.identity
    update();$('message').textContent='候補を取得中…'
    try{
      for(let start=0;start<state.total;start+=100){
        if(active.signal.aborted||identity!==state.identity)return
        if(state.limited)break
        if(state.hasPage(start))continue
        const [baselineSnapshotId,snapshotId]=identity.split('/')
        const params=new URLSearchParams({snapshot:snapshotId,baseline:baselineSnapshotId,start:String(start),view:'retest'})
        const response=await request('/api/v1/change-impact?'+params,{
          headers:{'X-SAEL-Session':snapshot.session||''},signal:active.signal})
        const page=await response.json()
        if(!response.ok)throw Error(page.message||'候補を取得できません。')
        if(active.signal.aborted)return
        checkImpactPage(page,snapshot,baselineSnapshotId,start,state.total)
        if(page.snapshotId!==snapshotId||state.identity!==identity)throw Error('比較版が変わりました。開き直してください。')
        state.accept(page);update()
      }
      $('message').textContent=state.limited?'保持上限に到達しました。部分下書きを保存できます。':
        '候補の取得が完了しました。'
    }catch(error){if(!active.signal.aborted)$('message').textContent=error.message}
    finally{if(controller===active){controller=null;update()}}
  }
  $('export').onclick=()=>{
    try{
      const data=state.export()
      const blob=new Blob([JSON.stringify(data,null,2)+'\n'],{type:'application/json'})
      const url=URL.createObjectURL(blob), link=document.createElement('a')
      link.href=url;link.download='retest-preview-'+data.snapshotId.slice(0,12)+'.json';link.click()
      setTimeout(()=>URL.revokeObjectURL(url),1000)
      $('message').textContent='下書きを保存しました。影響探索の完全性は未確認です。'+
        (data.allPagesLoaded&&data.detailsComplete?'':' 未取得または省略された範囲があります。')
    }catch(error){$('message').textContent=error.message}
  }
  return {root,show,hide,row}
}
