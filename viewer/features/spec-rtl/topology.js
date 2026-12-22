// Show only paths explicitly checked by Core. A component without an instance
// path is a definition and has no inferred connection to another component.
export function topology(components, limit=40, componentOf=value=>value){
  const nodes=[], byPath=new Map(), edges=[]
  let omitted=0
  function add(key,label,depth,component,status,parent){
    if(byPath.has(key)){
      const existing=byPath.get(key)
      if(component){existing.component=component;existing.status=status;existing.label=label}
      return existing
    }
    if(nodes.length>=limit)return null
    const node={key,label,depth,component,status,index:nodes.length}
    nodes.push(node);byPath.set(key,node)
    if(parent)edges.push([parent.index,node.index])
    return node
  }
  for(let index=0;index<components.length;index++){
    // The preview is bounded. Do not traverse a full SoC catalog after
    // filling it; the explorer provides access to the remaining hierarchy.
    if(nodes.length>=limit||index>=limit*8){omitted+=components.length-index;break}
    const component=componentOf(components[index])
    const typed=component.typedComponent, check=typed?.rtlCheck, instance=typed?.instanceCheck
    const module=check?.module||component.title||component.id
    if(!instance||instance.status==='unsupported'||!instance.path?.length){
      if(!add('definition:'+component.id,module,0,component.id,instance?'unsupported':'definition',null))omitted++
      continue
    }
    if(instance.path.length>8){omitted++;continue}
    let key='top:'+instance.topModule
    let parent=add(key,instance.topModule,0,null,'top',null)
    for(let i=0;i<instance.path.length&&parent;i++){
      key+='.'+instance.path[i]
      const last=i===instance.path.length-1
      parent=add(key,last?instance.path[i]+' · '+module:instance.path[i],i+1,
        last?component.id:null,last?instance.status:'instance',parent)
    }
    if(!parent)omitted++
  }
  return {nodes,edges,omitted}
}

const escape=value=>String(value).replaceAll('&','&amp;').replaceAll('<','&lt;')
  .replaceAll('>','&gt;').replaceAll('"','&quot;')

// Allocate one row per leaf, then center each parent over its children.
// The topology is a forest of explicitly verified instance paths.
export function layoutHierarchy(nodes,edges){
  const children=nodes.map(()=>[]), hasParent=new Set()
  for(const [parent,child] of edges){children[parent].push(child);hasParent.add(child)}
  const positions=new Array(nodes.length)
  let row=0
  function place(index){
    const descendants=children[index]
    let y
    if(!descendants.length)y=6+row++*48
    else{
      const ys=descendants.map(place)
      y=(ys[0]+ys[ys.length-1])/2
    }
    positions[index]={x:nodes[index].depth*200+8,y}
    return y
  }
  for(let i=0;i<nodes.length;i++)if(!hasParent.has(i))place(i)
  return {positions,width:nodes.length?(Math.max(...nodes.map(n=>n.depth))+1)*200:0,
    height:row?row*48+12:0}
}

export function topologyView(components,componentOf=value=>value){
  const {nodes,edges,omitted}=topology(components,40,componentOf)
  if(!nodes.length)return ''
  const {positions,width,height}=layoutHierarchy(nodes,edges)
  const x=n=>positions[n.index].x, y=n=>positions[n.index].y
  const paths=edges.map(([a,b])=>{
    const from=nodes[a],to=nodes[b],mid=x(from)+176
    return `<path d="M${x(from)+164} ${y(from)+17} H${mid} V${y(to)+17} H${x(to)}"/>`
  }).join('')
  const labels=nodes.map(n=>{
    const tag=n.component?'button':'span'
    const action=n.component?` data-topology-component="${escape(n.component)}"`:''
    return `<${tag} class="topology-node ${escape(n.status)}"${action} title="${escape(n.label)} · ${escape(n.status)}" data-x="${x(n)}" data-y="${y(n)}">${escape(n.label)}</${tag}>`
  }).join('')
  const roots=[...new Set(nodes.filter(n=>n.depth===0&&/^[A-Za-z_][A-Za-z0-9_$]{0,255}$/.test(n.label)).map(n=>n.label))]
  const explore=roots.map(name=>`<button data-explore-module="${escape(name)}">${escape(name)} の周辺階層</button>`).join('')
  return `<details><summary>RTL 階層 · ${nodes.length} 要素${omitted?' · 省略・未処理 '+omitted+' Component':''}</summary><div class="topology-scroll"><div class="topology-canvas" data-width="${width}" data-height="${height}"><svg width="${width}" height="${height}" aria-hidden="true">${paths}</svg>${labels}</div></div><div class="hierarchy-tools">${explore}</div><div class="hierarchy-explorer"></div></details>`
}

export function layoutTopology(panel){
  const canvas=panel.querySelector('.topology-canvas')
  if(!canvas)return
  canvas.style.width=canvas.dataset.width+'px'
  canvas.style.height=canvas.dataset.height+'px'
  for(const node of canvas.querySelectorAll('.topology-node')){
    node.style.left=node.dataset.x+'px'
    node.style.top=node.dataset.y+'px'
  }
}
