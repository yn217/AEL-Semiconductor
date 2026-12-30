// Deep links carry identifiers only. The caller must resolve them through the
// current authorized snapshot before revealing any source.
export function readWorkspaceDeepLink(hash,snapshot){
  const params=new URLSearchParams(hash.replace(/^#/,''))
  const mismatch=(key,expected)=>params.has(key)&&params.get(key)!==expected
  if(mismatch('project',snapshot.projectId)||mismatch('profile',snapshot.profileId))
    return {status:'scope-mismatch',params:new URLSearchParams()}
  if(mismatch('rev',snapshot.snapshotId))
    return {status:'revision-mismatch',params:new URLSearchParams(),requestedRevision:params.get('rev')}
  const rightKinds=new Set(['rtl','spec','pattern','sva','log','evidence','test'])
  if(params.has('right')&&!rightKinds.has(params.get('right')))params.delete('right')
  const idKeys=['req','pattern','checkpoint','gap','anchor','file','pin']
  for(const key of idKeys){
    const value=params.get(key)
    if(value!=null&&(!/^[A-Za-z0-9][A-Za-z0-9_.:/-]{0,511}$/.test(value)))params.delete(key)
  }
  return {status:'ok',params}
}
