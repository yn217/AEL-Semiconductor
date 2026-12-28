import {DIMENSIONS,computeWorkspaceLayout,drawerHeight} from './workspace-layout.mjs'

const px=value=>value+'px'
// The dock's tab row sits inside the drawer; keep the previous 104..210px panel height below it.
const DOCK_TAB_ROW=38

// Dimension tokens are CSS px; the viewport is read in CSS px (innerWidth/innerHeight), never
// multiplied by devicePixelRatio.
export function layoutVariables(layout,viewportHeight,drawerRequest){
  const d=DIMENSIONS
  const vars={
    '--ws-app':px(d.app),'--ws-context':px(d.context),'--ws-compare-toolbar':px(d.compareToolbar),
    '--ws-pane-tabs':px(d.paneTabs),'--ws-location':px(d.location),'--ws-trace':px(d.trace),
    '--ws-status':px(d.status),'--ws-navigator':px(d.navigator),
    '--ws-navigator-collapsed':px(d.navigatorCollapsed),'--ws-divider-hit':px(d.dividerHit),
    '--ws-body-min':px(d.bodyMinHeight),'--ws-pane-min':px(d.paneMinWidth)
  }
  const drawer=drawerHeight(drawerRequest,viewportHeight)
  if(drawer.status==='ok')vars['--ws-drawer']=px(drawer.height)
  return {vars,drawer,layout}
}

export function installWorkspaceLayout(win=window,doc=document){
  const root=doc.documentElement
  const toggle=doc.getElementById('navigator-toggle')
  const navigator=doc.getElementById('work-navigator')
  const dockToggle=doc.querySelector('[data-trace-toggle]')
  function apply(){
    const width=win.innerWidth,height=win.innerHeight
    const collapsed=toggle?toggle.getAttribute('aria-expanded')!=='true':undefined
    const navWidth=navigator?parseFloat(navigator.style.getPropertyValue('--navigator-width')):undefined
    const layout=computeWorkspaceLayout({width,height,navigatorCollapsed:collapsed,navigatorPx:navWidth})
    if(layout.status!=='ok'){root.dataset.layoutStatus='unknown';return layout}
    const request=Math.min(210,Math.max(104,height*0.2))+DOCK_TAB_ROW
    const {vars,drawer}=layoutVariables(layout,height,request)
    for(const [name,value] of Object.entries(vars))root.style.setProperty(name,value)
    if(drawer.status!=='ok')root.style.removeProperty('--ws-drawer')
    root.dataset.layoutStatus='ok'
    root.dataset.layoutMode=layout.mode
    root.dataset.navigatorDefault=layout.navigatorDefault
    root.dataset.drawerStatus=drawer.status
    if(dockToggle){
      const blocked=drawer.status!=='ok'&&dockToggle.getAttribute('aria-expanded')!=='true'
      dockToggle.disabled=blocked
      if(blocked)dockToggle.title='表示領域が足りないため確認ドックを開けません'
      else dockToggle.removeAttribute('title')
    }
    return layout
  }
  win.addEventListener('resize',apply)
  if(toggle)new MutationObserver(apply).observe(toggle,{attributes:true,attributeFilter:['aria-expanded']})
  if(navigator)new MutationObserver(apply).observe(navigator,{attributes:true,attributeFilter:['style']})
  apply()
  return apply
}
