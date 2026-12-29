import assert from 'node:assert/strict'
import {buildArtifactCatalogs,buildPaletteCatalog,scopePaletteCatalog} from '../viewer/services/search-catalog.mjs'
import {fileCatalog,searchKey} from '../viewer/features/spec-rtl/file-search.mjs'
import {paletteRowsInScope} from '../viewer/state/palette-scope.mjs'

const records=Array.from({length:12000},(_,i)=>i%4===0?
  {kind:'Artifact',id:'A'+i,path:'rtl/file'+i+'.sv',artifactKind:'rtl',hash:'hash'}:
  i%4===1?{kind:'Requirement',id:'REQ-'+i,title:'FIFO '+i}:
  i%4===2?{kind:'Component',id:'IP-'+i,extensions:{semiconductor:{rtlModule:'fifo'}}}:
  {kind:'VerificationPattern',id:'VP-'+i,title:'test'})
let yields=0
const options={batch:128,yieldControl:async()=>{yields++}}
const catalogs=await buildArtifactCatalogs(records,options)
assert.deepEqual(catalogs.files,fileCatalog(records))
assert.deepEqual(catalogs.all,fileCatalog(records,true))
const rows=await buildPaletteCatalog(records,catalogs.files,options)
assert.equal(rows.length,records.length)
assert.equal(rows.find(r=>r.id==='IP-2').text,searchKey('IP-2 fifo'))
for(const scope of ['all','requirements','components','patterns','files','invalid'])
  assert.deepEqual(await scopePaletteCatalog(rows,scope,options),paletteRowsInScope(rows,scope))
assert.ok(yields>100)
