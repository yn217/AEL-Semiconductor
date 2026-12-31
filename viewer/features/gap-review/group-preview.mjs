// A group confirmation must describe exactly the server-validated targets.
export function matchesGroupPreview(request,response){
  const data=response?.data
  if(!data||response.snapshotId!==request.expectedSnapshotId||response.profileId!==request.profileId||
     data.snapshotId!==request.expectedSnapshotId||data.profileId!==request.profileId||
     typeof data.previewDigest!=='string'||!data.previewDigest||!Array.isArray(data.targets)||
     data.targets.length!==request.reviews.length)return false
  const ids=new Set()
  return data.targets.every((target,index)=>{
    const expected=request.reviews[index]
    if(!target||ids.has(target.id))return false
    ids.add(target.id)
    return target.id===expected.targetId&&target.digest===expected.targetDigest&&target.reason===expected.reason.trim()
  })
}

// Keep confirmation bound to the exact preview order, including sampled groups.
export function confirmedGroupIds(targets,confirmed){
  if(!Array.isArray(targets)||!targets.length||!(confirmed instanceof Set))return null
  const ids=targets.map(t=>t.id)
  return new Set(ids).size===ids.length&&confirmed.size===ids.length&&ids.every(id=>confirmed.has(id))?ids:null
}
