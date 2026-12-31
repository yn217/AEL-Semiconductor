/** Session manifests contain navigation identifiers and positions only. */
const contextKeys=['project','profile','snapshot','instance']
const validContext=context=>!!context&&['project','profile','snapshot'].every(
  key=>typeof context[key]==='string'&&context[key].length>0&&context[key].length<=512)&&
  (context.instance==null||typeof context.instance==='string'&&context.instance.length>0&&context.instance.length<=512)
const identifier=value=>typeof value==='string'&&/^[A-Za-z][A-Za-z0-9_.:-]{0,159}$/.test(value)
export function createWorkspaceManifest(context,target,positions){
  if(!validContext(context))throw Error('Valid workspace context required')
  const clean={}
  for(const [pane,p] of Object.entries(positions||{})){
    if(!['spec','rtl','verification'].includes(pane)||!p||!identifier(p.art)||!/^[a-f0-9]{64}$/.test(p.hash||'')||
       !Number.isSafeInteger(p.line)||p.line<1||p.line>1e9||![p.x,p.offset].every(Number.isFinite)||
       p.x<0||p.x>1e9||Math.abs(p.offset)>1e5)continue
    clean[pane]={art:p.art,hash:p.hash,line:p.line,x:p.x,offset:p.offset,y:0}
  }
  return {schema:1,context:{project:context.project,profile:context.profile,snapshot:context.snapshot,
    instance:context.instance??null},target:identifier(target)?target:null,positions:clean}
}

export function readWorkspaceManifest(saved,context){
  if(!saved||saved.schema!==1)return {ok:false,reason:'unsupported-schema'}
  if(!validContext(saved.context)||!validContext(context)||!saved.positions||
     typeof saved.positions!=='object'||Array.isArray(saved.positions))return {ok:false,reason:'invalid-manifest'}
  for(const key of contextKeys)
    if((saved.context?.[key]??null)!==(context[key]??null))return {ok:false,reason:'context-changed'}
  const manifest=createWorkspaceManifest(context,saved.target,saved.positions)
  if((saved.target!=null&&!identifier(saved.target))||
     Object.keys(manifest.positions).length!==Object.keys(saved.positions).length)
    return {ok:false,reason:'invalid-position-or-target'}
  return {ok:true,manifest}
}
