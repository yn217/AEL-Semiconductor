import {PALETTE_FILE_KINDS,paletteRowInScope} from '../state/palette-scope.mjs'
import {yieldToEventLoop} from './cooperative-yield.mjs'
import {isComparableArtifact,searchKey} from '../features/spec-rtl/file-search.mjs'

// Build search indexes only when requested. Shared builds yield to the worker
// message loop so selection and cancellation messages can still be handled.
export async function buildArtifactCatalogs(records,{yieldControl=yieldToEventLoop,batch=2048}={}){
  const files=[],all=[]
  for(let i=0;i<records.length;i++){
    if(i&&i%batch===0)await yieldControl()
    const r=records[i]
    if(r.kind!=='Artifact')continue
    const row={id:r.id,kind:r.artifactKind,text:searchKey((r.path||'')+' '+r.id)}
    if(r.hash&&r.path)all.push(row)
    if(isComparableArtifact(r))files.push(row)
  }
  return {files,all}
}

export async function buildPaletteCatalog(records,files,{yieldControl=yieldToEventLoop,batch=2048}={}){
  const rows=[],kinds={Requirement:'requirements',VerificationPattern:'patterns',Component:'components'}
  for(let i=0;i<records.length;i++){
    if(i&&i%batch===0)await yieldControl()
    const r=records[i]
    if(!Object.hasOwn(kinds,r.kind))continue
    rows.push({id:r.id,category:kinds[r.kind],text:searchKey([r.id,r.title,r.parent,
      r.extensions?.semiconductor?.rtlModule].filter(Boolean).join(' '))})
  }
  for(let i=0;i<files.length;i++){
    if(i&&i%batch===0)await yieldControl()
    rows.push({...files[i],category:'files'})
  }
  return rows
}

export async function scopePaletteCatalog(rows,scope,{yieldControl=yieldToEventLoop,batch=2048}={}){
  if(scope==='all')return rows
  if(!['requirements','components','patterns','files',...Object.keys(PALETTE_FILE_KINDS)].includes(scope))return []
  const result=[]
  for(let i=0;i<rows.length;i++){
    if(i&&i%batch===0)await yieldControl()
    if(paletteRowInScope(rows[i],scope))result.push(rows[i])
  }
  return result
}
