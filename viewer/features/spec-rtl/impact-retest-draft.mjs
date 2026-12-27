// Local planning draft only. No execution, approval, or server writes.
export function retestItemKey(item){
  return item.obligationId?'obligation:'+item.profileId+':'+item.obligationId:
    'unresolved:'+item.profileId+':'+item.unresolvedId+':'+item.reason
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
          items.set(id,{item,include:true,reason:''});bytes+=cost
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
      const included=[],excluded=[],unresolved=[]
      for(const {item,include,reason} of items.values()){
        if(!item.obligationId){unresolved.push(item);continue}
        if(include)included.push(item)
        else{
          if(!reason.trim())throw Error(item.obligationId+' の除外理由が必要です。')
          excluded.push({...item,exclusionReason:reason.trim()})
        }
      }
      const detailsComplete=[...included,...excluded].every(item=>
        !item.detailsTruncated&&!(item.targetCount>item.targets?.length))
      return {format:'sael-retest-preview-v1',state:'draft',baselineSnapshotId,snapshotId,
        allPagesLoaded:this.complete,detailsComplete,impactCompleteness:'not_established',
        scopeComplete:false,loadedCount:items.size,totalCount:total,
        limitReached:limited,missingRanges:this.missingRanges(),
        context:{...context},included,excluded,unresolved,
        execution:'not_requested',approval:'not_applied'}
    }
  }
}

export function createRetestDraftPanel({snapshot,request}){
  const state=createRetestDraftState(), root=document.createElement('section')
  root.hidden=true
  root.setAttribute('aria-label','再検証計画のローカル下書き')
  root.innerHTML='<strong>再検証計画の下書き</strong><p>候補を確認し、除外する場合は理由を記入してください。実行と承認は行いません。</p>'+
    '<p data-count role="status"></p><p data-missing></p><button type="button" data-collect>上限まで候補を取得</button> '+
    '<button type="button" data-export>JSON を保存</button>'+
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
  let controller=null
  function update(){
    $('count').textContent='取得 '+state.loaded+' / '+state.total+' 件 · '+
      (state.complete?'全候補を取得済み':state.limited?'保持上限に到達 · 未取得範囲あり':'未取得範囲あり')
    const missing=state.missingRanges()
    $('missing').textContent=missing.length?'未取得の候補番号 '+missing.slice(0,8)
      .map(r=>(r.start+1)+'–'+r.endExclusive).join('、')+(missing.length>8?' ほか':''):''
    $('collect').disabled=state.complete||state.limited||!!controller
    $('export').disabled=!state.loaded||!!controller
  }
  function hide(){root.hidden=true;controller?.abort();controller=null}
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
    return box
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
        if(page.snapshotId!==snapshotId||page.baselineSnapshotId!==baselineSnapshotId||page.start!==start)
          throw Error('比較版が変わりました。開き直してください。')
        if(active.signal.aborted)return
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
