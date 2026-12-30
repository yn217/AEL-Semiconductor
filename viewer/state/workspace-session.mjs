/** Session manifests contain navigation identifiers and positions only. */
const identifier=value=>typeof value==='string'&&/^[A-Za-z][A-Za-z0-9_.:-]{0,159}$/.test(value)
export function createWorkspaceManifest(context,target,positions){
  const clean={}
  for(const [pane,p] of Object.entries(positions||{})){
    if(!['spec','rtl','verification'].includes(pane)||!p||!identifier(p.art)||!/^[a-f0-9]{64}$/.test(p.hash||'')||
       !Number.isSafeInteger(p.line)||p.line<1||![p.x,p.offset].every(Number.isFinite))continue
    clean[pane]={art:p.art,hash:p.hash,line:p.line,x:p.x,offset:p.offset,y:0}
  }
  return {schema:1,context:{project:context.project,profile:context.profile,snapshot:context.snapshot,
    instance:context.instance??null},target:identifier(target)?target:null,positions:clean}
}

export function readWorkspaceManifest(saved,context){
  if(!saved||saved.schema!==1)return {ok:false,reason:'unsupported-schema'}
  for(const key of ['project','profile','snapshot','instance'])
    if((saved.context?.[key]??null)!==(context[key]??null))return {ok:false,reason:'context-changed'}
  return {ok:true,manifest:createWorkspaceManifest(context,saved.target,saved.positions)}
}
