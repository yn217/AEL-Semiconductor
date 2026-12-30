export const PALETTE_SCOPES=Object.freeze([
  ['all','すべて'],['requirements','要求'],['components','IP・モジュール'],['patterns','検証パタン'],
  ['files','比較ファイル'],['spec-files','仕様ファイル'],['rtl-files','RTLファイル'],
  ['verification-files','検証ファイル'],['findings','レビュー指摘'],['commands','操作']
])

export const PALETTE_FILE_KINDS=Object.freeze({
  'spec-files':['spec'],'rtl-files':['rtl'],
  'verification-files':['test','uvm','sva','checker','coverage','log']
})
export function paletteRowInScope(row,scope){
  if(scope==='all')return true
  if(Object.hasOwn(PALETTE_FILE_KINDS,scope))
    return row.category==='files'&&PALETTE_FILE_KINDS[scope].includes(row.kind)
  return row.category===scope
}

// The worker searches only records in the selected scope. Commands stay local.
export function paletteRowsInScope(rows,scope){
  if(scope==='all')return rows
  if(!['requirements','components','patterns','files',...Object.keys(PALETTE_FILE_KINDS)].includes(scope))return []
  return rows.filter(row=>paletteRowInScope(row,scope))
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
  // Display labels can coincide across profiles, snapshots and instances.
  if(paletteTarget(command,before)!==paletteTarget(command,after))return false
  const keys=command.target==='project'?['projectScopeKey']:
    command.target==='related'?['projectScopeKey','relatedScopeKey']:
    command.target==='spec'?['projectScopeKey','specScopeKey']:
    command.target==='right'?['projectScopeKey','rightScopeKey']:['projectScopeKey']
  return keys.every(key=>(before?.[key]??null)===(after?.[key]??null))
}

// Keep navigation state in memory only. Search terms can contain source text.
export function createPaletteHistory(){
  const entries=new Map()
  return {
    save(scope,{term='',offset=0,selected=null,scrollTop=0}={}){
      if(!PALETTE_SCOPES.some(([id])=>id===scope))return
      entries.set(scope,{term:String(term),offset:Number.isSafeInteger(offset)&&offset>=0?offset:0,selected,
        scrollTop:Number.isFinite(scrollTop)&&scrollTop>=0?scrollTop:0})
    },
    read(scope){return {...(entries.get(scope)||{term:'',offset:0,selected:null,scrollTop:0})}}
  }
}

export function paletteResultContext(record,snapshot){
  const revision=record.revision||record.snapshotId||snapshot?.snapshotId
  const profile=record.profileId||snapshot?.profileId
  const state=record.reviewState||record.status
  return [revision&&'版 '+revision,profile&&'構成 '+profile,state&&'状態 '+state].filter(Boolean).join(' · ')
}
