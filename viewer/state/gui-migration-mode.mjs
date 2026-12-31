// Presentation-only transitions never modify project records or drafts.
export function migrationModeKey(project,profile){
  if(typeof project!=='string'||!project||typeof profile!=='string'||!profile)return null
  return ['sael.gui-migration.v1',project,profile].map(encodeURIComponent).join(':')
}
const valid=mode=>mode==='guided'||mode==='standard'
function decode(raw){
  if(valid(raw))return {mode:raw,previous:null}
  try{
    const record=JSON.parse(raw)
    // Earlier stored preferences may contain only the mode. Preserve that
    // choice without inventing a rollback destination or revision.
    if(valid(record?.mode))return {...record,previous:valid(record.previous)&&record.previous!==record.mode?record.previous:null}
  }catch{}
  return {mode:'guided',previous:null}
}
function cleanHistory(record){
  if(!Array.isArray(record?.history))return []
  return record.history.filter(item=>item&&valid(item.from)&&valid(item.to)&&item.from!==item.to&&
    ['change','rollback'].includes(item.action)&&typeof item.at==='string'&&
    /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$/.test(item.at))
    .slice(-20).map(({from,to,action,at})=>({from,to,action,at}))
}
export function readMigrationHistory(storage,project,profile){
  const key=migrationModeKey(project,profile)
  try{return key?cleanHistory(decode(storage.getItem(key))):[]}catch{return []}
}
export function readMigrationMode(storage,project,profile){
  const key=migrationModeKey(project,profile)
  try{return key?decode(storage.getItem(key)).mode:'guided'}catch{return 'guided'}
}
export function previewMigrationChange(storage,project,profile,desired,rollback=false){
  const key=migrationModeKey(project,profile)
  if(!key)return null
  try{
    const token=storage.getItem(key),record=decode(token)
    const next=rollback?record.previous:desired
    if(!valid(next)||next===record.mode)return null
    return {key,token,from:record.mode,to:next,rollback}
  }catch{return null}
}
export function applyMigrationChange(storage,project,profile,preview){
  const key=migrationModeKey(project,profile)
  if(!key||!preview||preview.key!==key||!valid(preview.to))return false
  try{
    const raw=storage.getItem(key),current=decode(raw)
    if(raw!==preview.token||current.mode!==preview.from||preview.to===current.mode||
      (preview.rollback&&current.previous!==preview.to))return false
    const revision=globalThis.crypto?.randomUUID?.()??String(Date.now())+'-'+Math.random()
    const history=[...cleanHistory(current),{from:current.mode,to:preview.to,
      action:preview.rollback?'rollback':'change',at:new Date().toISOString()}].slice(-20)
    storage.setItem(key,JSON.stringify({mode:preview.to,previous:current.mode,revision,history}))
    return true
  }catch{return false}
}
export function writeMigrationMode(storage,project,profile,mode){
  if(!valid(mode))return false
  if(readMigrationMode(storage,project,profile)===mode){
    try{return !!migrationModeKey(project,profile)&&storage.getItem(migrationModeKey(project,profile))!==undefined}catch{return false}
  }
  return applyMigrationChange(storage,project,profile,previewMigrationChange(storage,project,profile,mode))
}
