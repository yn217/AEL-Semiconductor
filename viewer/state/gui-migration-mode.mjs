// Local presentation preference. This never changes canonical records or release approval.
export function migrationModeKey(project,profile){
  if(typeof project!=='string'||!project||typeof profile!=='string'||!profile)return null
  return ['sael.gui-migration.v1',project,profile].map(encodeURIComponent).join(':')
}

export function readMigrationMode(storage,project,profile){
  const key=migrationModeKey(project,profile)
  if(!key)return 'guided'
  try{
    const value=storage.getItem(key)
    return value==='standard'||value==='guided'?value:'guided'
  }catch{return 'guided'}
}

export function writeMigrationMode(storage,project,profile,mode){
  const key=migrationModeKey(project,profile)
  if(!key||!['standard','guided'].includes(mode))return false
  try{storage.setItem(key,mode);return true}catch{return false}
}
