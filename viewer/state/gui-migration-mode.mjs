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
    if(valid(record?.mode)&&valid(record.previous)&&typeof record.revision==='string')return record
  }catch{}
  return {mode:'guided',previous:null}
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
    storage.setItem(key,JSON.stringify({mode:preview.to,previous:current.mode,revision}))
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
