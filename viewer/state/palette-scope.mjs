export const PALETTE_SCOPES=Object.freeze([
  ['all','すべて'],['requirements','要求'],['components','IP・モジュール'],['patterns','検証パタン'],['files','比較ファイル'],['commands','操作']
])

// The worker searches only records in the selected scope. Commands stay local.
export function paletteRowsInScope(rows,scope){
  if(scope==='all')return rows
  if(!['requirements','components','patterns','files'].includes(scope))return []
  return rows.filter(row=>row.category===scope)
}

export function paletteCommands(registry,context,term=''){
  const query=term.trim().normalize('NFKC').toLocaleLowerCase()
  return registry.list().filter(command=>command.palette===true)
    .map(command=>registry.describe(command.id,context))
    .filter(command=>[command.id,command.label,command.scope].join(' ').normalize('NFKC').toLocaleLowerCase().includes(query))
}

// Navigation commands must not silently acquire a different target while the palette is open.
export function paletteTarget(command,context){
  if(command.target==='related')return context.relatedTarget||'対象なし'
  if(command.target==='project')return context.projectTarget||'プロジェクト'
  if(command.target==='spec')return '仕様ペイン'
  if(command.target==='right')return '比較ペイン'
  return 'ワークベンチ'
}

export function samePaletteTarget(command,before,after){
  return paletteTarget(command,before)===paletteTarget(command,after)
}

// Keep navigation state in memory only. Search terms can contain source text.
export function createPaletteHistory(){
  const entries=new Map()
  return {
    save(scope,{term='',offset=0,selected=null}={}){
      if(!PALETTE_SCOPES.some(([id])=>id===scope))return
      entries.set(scope,{term:String(term),offset:Number.isSafeInteger(offset)&&offset>=0?offset:0,selected})
    },
    read(scope){return {...(entries.get(scope)||{term:'',offset:0,selected:null})}}
  }
}

export function paletteResultContext(record,snapshot){
  const revision=record.revision||record.snapshotId||snapshot?.snapshotId
  const profile=record.profileId||snapshot?.profileId
  const state=record.reviewState||record.status
  return [revision&&'版 '+revision,profile&&'構成 '+profile,state&&'状態 '+state].filter(Boolean).join(' · ')
}
