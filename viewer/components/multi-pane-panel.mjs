import {tabKey,setPinned,setFollow,swap,maximize,restore,visiblePaneIds,recordHistory,stepHistory,changeContext,resolveLayout,applyLayout} from './multi-pane.mjs'

const PANE_LABEL={L:'左ペイン',R:'右ペイン',C:'3つ目のペイン'}

// Pure view model so the DOM and the tests read the same facts. Unknown tab versions are reported as 未判定, not as current.
export function describePanel(ws,missing=null){
  const visible=new Set(visiblePaneIds(ws))
  return {
    layoutMode:ws.layoutMode,
    canSwap:ws.layoutMode!=='maximized'&&ws.panes.length>=2,
    canRestore:ws.layoutMode==='maximized',
    canBack:ws.historyIndex>0,
    canForward:ws.historyIndex>=0&&ws.historyIndex<ws.history.length-1,
    canThree:ws.layoutAvailable===true&&ws.layoutMode!=='maximized',
    three:ws.layoutMode==='three',
    contextEpoch:ws.contextEpoch,
    related:ws.related.length,
    missing,
    panes:ws.panes.map(pane=>{
      const active=pane.tabs.find(tab=>tabKey(tab)===pane.activeTab)
      const known=!!(active?.snapshotId&&active?.profileId&&ws.context?.snapshotId&&ws.context?.profileId)
      const current=known&&active.snapshotId===ws.context.snapshotId&&active.profileId===ws.context.profileId
      return {id:pane.id,label:pane.label||PANE_LABEL[pane.id]||pane.id,visible:(ws.visibleIds?ws.visibleIds.includes(pane.id):visible.has(pane.id)),activeTab:pane.activeTab,
        pinned:pane.activeTab!==null&&pane.pinned.includes(pane.activeTab),follow:pane.followMode==='on',
        scrollTop:pane.viewState.scrollTop,tabCount:pane.tabs.length,
        controls:pane.controls||{pin:true,follow:true,maximize:true},
        version:!known?'未判定':current?'現行版':'旧版'}
    })
  }
}

// available(context) -> true only when that snapshot is known readable; anything else is treated as missing.
export function mountMultiPanePanel({document,root,workspace,available=()=>true,openCurrent=()=>{},onChange=()=>{},onCommand=null}){
  const state={ws:workspace,missing:null}
  let renderTimer=null
  const dispatch=(op,...args)=>{
    // In the live viewer the source panes own navigation and view state.
    // Delegate commands and render the next workspace supplied by update().
    if(onCommand){onCommand(op,...args);return}
    const before=state.ws
    switch(op){
      case 'pin':case 'unpin':{
        const pane=before.panes.find(p=>p.id===args[0]), r=setPinned(before,args[0],pane?.activeTab,op==='pin')
        if(!r.error)state.ws=r.ws;break}
      case 'follow':state.ws=setFollow(before,args[0],args[1]);break
      case 'swap':state.ws=swap(before);break
      case 'maximize':state.ws=maximize(before,args[0]);break
      case 'restore':state.ws=restore(before);break
      case 'layout':{
        const r=applyLayout(before,resolveLayout(args[0],args[1]))
        if(!r.error)state.ws=r.ws
        break}
      case 'record':state.ws=recordHistory(before,'explicit');break
      case 'context':state.ws=changeContext(before,args[0]);break
      case 'back':case 'forward':{
        const r=stepHistory(before,op==='back'?-1:1,available)
        if(!r.error){state.ws=r.ws;state.missing=r.missing||null}
        break}
      case 'open-current':
        state.missing=null;openCurrent(state.ws.context);break
    }
    if(op!=='back'&&op!=='forward'&&op!=='open-current')state.missing=null
    onChange(op,args,state.ws)
    render()
  }
  function button(label,id,onclick,{pressed,disabled}={}){
    const b=document.createElement('button')
    b.type='button';b.textContent=label;b.dataset.mpAction=id
    if(pressed!==undefined)b.setAttribute('aria-pressed',String(pressed))
    b.disabled=!!disabled
    b.addEventListener('click',onclick)
    return b
  }
  function render(){
    const model=describePanel(state.ws,state.missing)
    const focused=document.activeElement
    const focusAction=root.contains?.(focused)?focused?.dataset?.mpAction:null
    const focusPane=focusAction?focused.closest?.('[data-mp-pane]')?.dataset.mpPane:null
    root.replaceChildren()
    const bar=document.createElement('div');bar.dataset.mpBar='layout'
    bar.append(
      button('戻る','back',()=>dispatch('back'),{disabled:!model.canBack}),
      button('進む','forward',()=>dispatch('forward'),{disabled:!model.canForward}),
      button('左右交換','swap',()=>dispatch('swap'),{disabled:!model.canSwap}),
      button('3ペイン','three',()=>dispatch('layout',model.three?0:state.ws.layoutWidth,3),
        {pressed:model.three,disabled:!model.canThree}),
      button('元のレイアウトに戻す','restore',()=>dispatch('restore'),{disabled:!model.canRestore}))
    root.append(bar)
    for(const pane of model.panes){
      const row=document.createElement('div');row.dataset.mpPane=pane.id;row.dataset.visible=String(pane.visible)
      const label=document.createElement('span')
      label.textContent=pane.label+' · '+pane.version+(pane.pinned?' · 固定中':'')
      row.append(label,
        button(pane.pinned?'固定解除':'固定','pin',()=>dispatch(pane.pinned?'unpin':'pin',pane.id),{pressed:pane.pinned,disabled:pane.activeTab===null||!pane.controls.pin}),
        button('Follow','follow',()=>dispatch('follow',pane.id,!pane.follow),{pressed:pane.follow,disabled:!pane.controls.follow}),
        button('最大化','maximize',()=>dispatch('maximize',pane.id),{disabled:model.layoutMode==='maximized'||!pane.controls.maximize}))
      root.append(row)
    }
    if(model.missing){
      const note=document.createElement('div');note.setAttribute('role','alert');note.dataset.mpMissing=model.missing.reason
      note.textContent='履歴の版 '+(model.missing.snapshotId??'不明')+' を読み取れません（理由: snapshot-missing）'
      note.append(button('現行版を開く','open-current',()=>dispatch('open-current')))
      root.append(note)
    }
    if(focusAction){
      const buttons=[...root.querySelectorAll('[data-mp-action]')]
      const replacement=buttons.find(b=>b.dataset.mpAction===focusAction&&
        (b.closest('[data-mp-pane]')?.dataset.mpPane||null)===(focusPane||null))
      if(replacement&&!replacement.disabled)replacement.focus({preventScroll:true})
    }
  }
  render()
  return {dispatch,render,update(workspace,missing=null,defer=false){
    state.ws=workspace;state.missing=missing
    if(defer){
      if(renderTimer===null)renderTimer=setTimeout(()=>{renderTimer=null;render()},0)
    }else render()
  },
    get ws(){return state.ws},get missing(){return state.missing}}
}
