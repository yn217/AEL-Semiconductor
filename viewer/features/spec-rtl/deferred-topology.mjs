import {createLazyFeature} from '../../services/lazy-action.mjs'

// Keep the disclosure available while deferring graph construction until it
// is visible. A selection change invalidates any pending graph rendering.
export function createDeferredTopology(panel,onError=()=>{}){
  let components=null, generation=0, module=null
  const ensure=createLazyFeature(async()=>{module=await import('./topology.js')})
  function placeholder(open=false){
    panel.replaceChildren()
    if(!components?.length){panel.hidden=true;return}
    const details=document.createElement('details')
    const summary=document.createElement('summary')
    summary.textContent='RTL 階層 · '+components.length+' Component'
    details.append(summary);panel.append(details);panel.hidden=false
    if(open)details.open=true
  }
  async function render(){
    const version=generation, details=panel.querySelector('details')
    if(!details?.open||!components?.length)return
    try{
      await ensure()
      if(version!==generation||!details.isConnected||!details.open)return
      const html=module.topologyView(components,item=>item.component)
      if(!html){panel.replaceChildren();panel.hidden=true;return}
      panel.innerHTML=html
      const next=panel.querySelector('details')
      next.dataset.rendered='true'
      next.open=true
      module.layoutTopology(panel)
    }catch(error){if(version===generation)onError(error)}
  }
  panel.addEventListener('toggle',event=>{
    if(event.target.parentElement!==panel||!event.target.open||event.target.dataset.rendered)return
    render()
  },true)
  return {update(next){
    if(next===components)return
    const open=panel.querySelector('details')?.open??false
    components=next;generation++
    placeholder(open)
    if(open)render()
  }}
}
