import {mountSignalDataflowView} from './signal-dataflow-view.mjs'
import {createPathSession} from './signal-dataflow.mjs'
import {mountRegisteredDiagram} from './registered-diagram.mjs'

// The host supplies the existing elaboration loader and source navigation.
export function setupSignalDataflow({button,context,request,openSource,openWaveSignal}){
  const doc=button.ownerDocument, make=(tag,text)=>{const n=doc.createElement(tag);if(text!==undefined)n.textContent=text;return n}
  const dialog=make('dialog'), heading=make('h2','信号・データフロー追跡'), close=make('button','閉じる')
  dialog.className='relation-dialog';dialog.setAttribute('aria-label','信号・データフロー追跡')
  const status=make('p'), form=make('form'), select=make('select'), direction=make('select')
  const search=make('input'),prevPage=make('button','前の信号'),nextPage=make('button','次の信号'),pageInfo=make('span')
  search.type='search';search.placeholder='instance・信号を検索';search.maxLength=128
  search.setAttribute('aria-label','信号を検索')
  prevPage.type=nextPage.type='button'
  status.setAttribute('role','status');select.setAttribute('aria-label','対象信号');direction.setAttribute('aria-label','追跡方向')
  for(const [v,t] of [['downstream','下流'],['upstream','上流']]){const o=make('option',t);o.value=v;direction.append(o)}
  const msb=make('input'),lsb=make('input'),control=make('input'),stop=make('input'),run=make('button','追跡')
  msb.type=lsb.type='number';msb.placeholder='msb';lsb.placeholder='lsb'
  msb.setAttribute('aria-label','slice msb');lsb.setAttribute('aria-label','slice lsb')
  control.type=stop.type='checkbox';stop.checked=true
  const depth=make('input'),budget=make('input')
  depth.type=budget.type='number';depth.min='1';depth.max='12';depth.value='4'
  budget.min='1';budget.max='500';budget.value='100'
  depth.setAttribute('aria-label','最大追跡深度');budget.setAttribute('aria-label','信号数上限')
  const label=(text,input)=>{const n=make('label',text+' ');n.append(input);return n}
  form.append(search,select,prevPage,nextPage,pageInfo,direction,msb,lsb,label('深度',depth),label('信号数上限',budget),label('制御依存',control),label('FF/CDCで停止',stop),run)
  const body=make('section'), expand=make('button','境界の次段を展開');expand.disabled=true
  const frontier=make('select');frontier.setAttribute('aria-label','展開する境界')
  const pathSelect=make('select');pathSelect.setAttribute('aria-label','強調する依存経路')
  const history=make('button','前の経路へ');history.disabled=true
  const diagram=make('details');diagram.append(make('summary','回路図と登録根拠を確認'))
  let suspended=false
  const disposeDiagram=mountRegisteredDiagram(diagram,{request,context,openWaveSignal:openWaveSignal?async args=>{
    const restore=args.returnToDiagram
    suspended=true;dialog.close()
    try{
      const opened=await openWaveSignal({...args,returnToDiagram:()=>{
        if(!restore())return false
        suspended=false;dialog.showModal();return true
      }})
      if(opened===false)throw Error('波形を開けませんでした。')
    }catch(error){suspended=false;dialog.showModal();status.textContent=error.message}
  }:null,openSource:async anchor=>{
    await openSource(anchor)
    dialog.close()
  }})
  dialog.append(heading,close,status,form,frontier,expand,history,pathSelect,body,diagram);doc.body.append(dialog)
  const session=createPathSession(), previous=[]
  let query=null, expanded=new Set(), last=null, generation=0, selected='', log=[]
  let inventorySeq=0, offset=0, nextOffset=null, searchTimer, pathRequest, inventoryRequest
  const fetchJson=async(url,signal)=>{const r=await request(url,{signal});if(!r.ok)throw Error('信号フローを取得できません。再試行してください。');return r.json()}
  const base=id=>'/api/signal-dataflow/'+encodeURIComponent(id)
  const draw=path=>{
    disposeDiagram.setPath(path)
    // No fixed diagram is supplied by the elaboration result. Unmatched paths
    // remain in the endpoint list until an existing diagram is available.
    pathSelect.replaceChildren()
    const empty=make('option','経路を選択');empty.value='';pathSelect.append(empty)
    for(const ref of new Set((path.edges||[]).map(e=>e.dependencyRef))){
      const o=make('option',ref);o.value=ref;pathSelect.append(o)
    }
    pathSelect.value=selected
    mountSignalDataflowView({root:body,doc,diagram:{nodes:[],edges:[]},path,
      selectedDependencyRefs:new Set(selected?[selected]:[]),operationLog:log,
      snapshotId:context().snapshotId,profileId:context().profileId,onTrace:(ep,selection)=>{
        const c=context()
        if(c.snapshotId!==path.snapshotId||c.profileId!==path.profileId)return
        void load({...query,instanceRef:ep.instanceRef,signalRef:ep.signalRef,selection,
          direction:direction.value},new Set(),true)
      },onSource:async span=>{
        try{await openSource(span);log.push('原文へ '+span.artifactId);dialog.close()}
        catch(error){status.textContent=error.message}
      }})
    frontier.replaceChildren()
    const byRef=new Map((path.edges||[]).map(e=>[e.dependencyRef,e]))
    for(const f of path.frontier||[]){
      if(expanded.has(f.dependencyRef))continue
      const edge=byRef.get(f.dependencyRef),endpoint=f.direction==='up'?edge?.fromEndpoint:edge?.toEndpoint
      const option=make('option',f.boundary+' · '+(endpoint?.signalRef||f.dependencyRef))
      option.value=f.dependencyRef;frontier.append(option)
    }
    expand.disabled=frontier.options.length===0
    history.disabled=!previous.length
  }
  async function load(q,open,saveHistory){
    pathRequest?.abort();const controller=pathRequest=new AbortController()
    const c=context(), ticket=session.begin(c.snapshotId,c.profileId), seq=++generation
    status.textContent='構造依存を取得中…'
    try{
      const params=new URLSearchParams({query:JSON.stringify(q),expand:JSON.stringify([...open])})
      const path=await fetchJson(base(c.snapshotId)+'?'+params,controller.signal)
      if(seq!==generation||context().snapshotId!==c.snapshotId||context().profileId!==c.profileId||!session.accept(ticket,path))return
      if(saveHistory&&last){
        previous.push({path:last,query,expanded:new Set(expanded)})
        if(previous.length>50)previous.shift()
      }
      query=q;expanded=open;last=path;selected='';log.push('構造依存を取得');draw(path)
      status.textContent='構造依存の候補 · 未対応解析 '+path.omittedCount+' 件'+(path.status==='partial'?' · 部分表示 '+path.reason:'')
    }catch(error){if(!controller.signal.aborted&&seq===generation)status.textContent=error.message+(last?' · 前の経路を保持':'')}
  }
  async function inventoryPage(start=0){
    inventoryRequest?.abort();const controller=inventoryRequest=new AbortController()
    const seq=++inventorySeq,c=context(),params=new URLSearchParams({offset:String(start),limit:'100',search:search.value})
    run.disabled=prevPage.disabled=nextPage.disabled=true
    try{
      const inventory=await fetchJson(base(c.snapshotId)+'?'+params,controller.signal)
      const now=context()
      if(seq!==inventorySeq||now.snapshotId!==c.snapshotId||now.profileId!==c.profileId||
        inventory.snapshotId!==c.snapshotId||inventory.profileId!==c.profileId)return
      offset=inventory.offset;nextOffset=inventory.nextOffset
      select.replaceChildren()
      for(const ep of inventory.endpoints){const o=make('option',ep.label+' · '+ep.signalRef);o.value=JSON.stringify(ep);select.append(o)}
      prevPage.disabled=offset===0;nextPage.disabled=nextOffset==null
      run.disabled=!inventory.endpoints.length
      pageInfo.textContent=inventory.total?(offset+1)+'–'+(offset+inventory.endpoints.length)+' / '+inventory.total:'0 / 0'
      status.textContent='信号候補 · 未対応解析 '+inventory.omittedCount+' 件'
    }catch(error){if(!controller.signal.aborted&&seq===inventorySeq)status.textContent=error.message}
  }
  search.oninput=()=>{
    ++inventorySeq;inventoryRequest?.abort();run.disabled=true;clearTimeout(searchTimer)
    searchTimer=setTimeout(()=>void inventoryPage(0),200)
  }
  prevPage.onclick=()=>void inventoryPage(Math.max(0,offset-100))
  nextPage.onclick=()=>{if(nextOffset!=null)void inventoryPage(nextOffset)}
  button.onclick=async()=>{
    suspended=false
    const c=context(), seq=++generation
    dialog.showModal();search.value='';run.disabled=true;status.textContent='エラボレーションを取得中…'
    try{
      await fetchJson('/api/elaboration/'+encodeURIComponent(c.snapshotId))
      if(seq!==generation||context().snapshotId!==c.snapshotId||context().profileId!==c.profileId)return
      await inventoryPage(0)
    }catch(error){if(seq===generation)status.textContent=error.message}
  }
  form.onsubmit=event=>{
    event.preventDefault()
    try{
      const ep=JSON.parse(select.value), c=context()
      if((msb.value==='')!==(lsb.value===''))throw Error('slice の両端を入力してください。')
      const selection=msb.value===''?{kind:'whole'}:{kind:'packed_slice',msb:Number(msb.value),lsb:Number(lsb.value)}
      const maxDepth=Number(depth.value),nodeBudget=Number(budget.value)
      if(!Number.isInteger(maxDepth)||maxDepth<1||maxDepth>12||!Number.isInteger(nodeBudget)||nodeBudget<1||nodeBudget>500)
        throw Error('深度は1〜12、信号数上限は1〜500で指定してください。')
      void load({snapshotId:c.snapshotId,profileId:c.profileId,instanceRef:ep.instanceRef,signalRef:ep.signalRef,
        selection,direction:direction.value,maxDepth,nodeBudget,includeControl:control.checked,
        stopAtSequential:stop.checked},new Set(),true)
    }catch(error){status.textContent=error.message}
  }
  expand.onclick=()=>{
    if(!query||!last||!frontier.value)return
    const open=new Set(expanded)
    open.add(frontier.value)
    void load(query,open,true)
  }
  history.onclick=()=>{
    const c=context()
    let item=previous.pop()
    while(item&&(item.path.snapshotId!==c.snapshotId||item.path.profileId!==c.profileId))item=previous.pop()
    if(!item){
      history.disabled=true
      status.textContent='以前の経路は現在の版・プロファイルで復元できません。再探索してください。'
      return
    }
    ++generation;pathRequest?.abort();last=item.path;query=item.query;expanded=item.expanded
    draw(last);status.textContent='前の経路を表示しています。'
  }
  pathSelect.onchange=()=>{selected=pathSelect.value;log.push('経路選択 '+selected);if(last)draw(last)}
  close.onclick=()=>dialog.close()
  dialog.onclose=()=>{if(suspended)return;++generation;++inventorySeq;pathRequest?.abort();inventoryRequest?.abort();clearTimeout(searchTimer);disposeDiagram.dispose();button.focus()}
  return dialog
}
