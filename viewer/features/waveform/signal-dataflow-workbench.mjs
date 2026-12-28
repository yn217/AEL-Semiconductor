import {mountSignalDataflowView} from './signal-dataflow-view.mjs'
import {createPathSession} from './signal-dataflow.mjs'

// The host supplies the existing elaboration loader and source navigation.
export function setupSignalDataflow({button,context,request,openSource}){
  const doc=button.ownerDocument, make=(tag,text)=>{const n=doc.createElement(tag);if(text!==undefined)n.textContent=text;return n}
  const dialog=make('dialog'), heading=make('h2','信号・データフロー追跡'), close=make('button','閉じる')
  dialog.className='relation-dialog';dialog.setAttribute('aria-label','信号・データフロー追跡')
  const status=make('p'), form=make('form'), select=make('select'), direction=make('select')
  status.setAttribute('role','status');select.setAttribute('aria-label','対象信号');direction.setAttribute('aria-label','追跡方向')
  for(const [v,t] of [['downstream','下流'],['upstream','上流']]){const o=make('option',t);o.value=v;direction.append(o)}
  const msb=make('input'),lsb=make('input'),control=make('input'),stop=make('input'),run=make('button','追跡')
  msb.type=lsb.type='number';msb.placeholder='msb';lsb.placeholder='lsb'
  msb.setAttribute('aria-label','slice msb');lsb.setAttribute('aria-label','slice lsb')
  control.type=stop.type='checkbox';stop.checked=true
  const label=(text,input)=>{const n=make('label',text+' ');n.append(input);return n}
  form.append(select,direction,msb,lsb,label('制御依存',control),label('FF/CDCで停止',stop),run)
  const body=make('section'), expand=make('button','境界の次段を展開');expand.disabled=true
  const pathSelect=make('select');pathSelect.setAttribute('aria-label','強調する依存経路')
  const history=make('button','前の経路へ');history.disabled=true
  dialog.append(heading,close,status,form,expand,history,pathSelect,body);doc.body.append(dialog)
  const session=createPathSession(), previous=[]
  let query=null, expanded=new Set(), last=null, generation=0, selected='', log=[]
  const fetchJson=async(url)=>{const r=await request(url);if(!r.ok)throw Error('信号フローを取得できません。再試行してください。');return r.json()}
  const base=id=>'/api/signal-dataflow/'+encodeURIComponent(id)
  const draw=path=>{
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
    expand.disabled=!(path.frontier||[]).some(f=>!expanded.has(f.dependencyRef))
    history.disabled=!previous.length
  }
  async function load(q,open,saveHistory){
    const c=context(), ticket=session.begin(c.snapshotId,c.profileId), seq=++generation
    status.textContent='構造依存を取得中…'
    try{
      const params=new URLSearchParams({query:JSON.stringify(q),expand:JSON.stringify([...open])})
      const path=await fetchJson(base(c.snapshotId)+'?'+params)
      if(seq!==generation||context().snapshotId!==c.snapshotId||context().profileId!==c.profileId||!session.accept(ticket,path))return
      if(saveHistory&&last)previous.push({path:last,query,expanded:new Set(expanded)})
      query=q;expanded=open;last=path;selected='';log.push('構造依存を取得');draw(path)
      status.textContent='構造依存の候補 · 未対応解析 '+path.omittedCount+' 件'+(path.status==='partial'?' · 部分表示 '+path.reason:'')
    }catch(error){if(seq===generation)status.textContent=error.message+(last?' · 前の経路を保持':'')}
  }
  button.onclick=async()=>{
    const c=context(), seq=++generation
    dialog.showModal();status.textContent='エラボレーションを取得中…'
    try{
      await fetchJson('/api/elaboration/'+encodeURIComponent(c.snapshotId))
      const inventory=await fetchJson(base(c.snapshotId))
      if(seq!==generation||context().snapshotId!==c.snapshotId||inventory.profileId!==c.profileId)return
      select.replaceChildren()
      for(const ep of inventory.endpoints){const o=make('option',ep.label+' · '+ep.signalRef);o.value=JSON.stringify(ep);select.append(o)}
      status.textContent=inventory.endpoints.length?'対象を選択してください。表示候補 '+inventory.endpoints.length+' / '+inventory.total+
        ' · 未対応解析 '+inventory.omittedCount+' 件':'解析可能な接続がありません。'
      run.disabled=!inventory.endpoints.length
    }catch(error){if(seq===generation)status.textContent=error.message}
  }
  form.onsubmit=event=>{
    event.preventDefault()
    try{
      const ep=JSON.parse(select.value), c=context()
      if((msb.value==='')!==(lsb.value===''))throw Error('slice の両端を入力してください。')
      const selection=msb.value===''?{kind:'whole'}:{kind:'packed_slice',msb:Number(msb.value),lsb:Number(lsb.value)}
      void load({snapshotId:c.snapshotId,profileId:c.profileId,instanceRef:ep.instanceRef,signalRef:ep.signalRef,
        selection,direction:direction.value,maxDepth:4,nodeBudget:100,includeControl:control.checked,
        stopAtSequential:stop.checked},new Set(),true)
    }catch(error){status.textContent=error.message}
  }
  expand.onclick=()=>{
    if(!query||!last)return
    const open=new Set(expanded)
    for(const f of last.frontier||[])open.add(f.dependencyRef)
    void load(query,open,true)
  }
  history.onclick=()=>{
    const item=previous.pop();if(!item)return
    ++generation;last=item.path;query=item.query;expanded=item.expanded;draw(last);status.textContent='前の経路を表示しています。'
  }
  pathSelect.onchange=()=>{selected=pathSelect.value;log.push('経路選択 '+selected);if(last)draw(last)}
  close.onclick=()=>dialog.close()
  dialog.onclose=()=>{++generation;button.focus()}
  return dialog
}
