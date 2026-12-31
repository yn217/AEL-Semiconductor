import assert from 'node:assert/strict'
import {loadDockComparison,comparisonDockPages} from '../viewer/features/workflow/comparison-dock.mjs'
const anchor=(id,artifact)=>({id,artifact,valid:true,snapshot:{span:{startLine:1,startColumn:1,endLine:2,endColumn:1}}})
const trace={id:'T',relation:'implemented_by',reviewState:'approved',from:{id:'R'},to:{id:'RTL'}}
const result=await loadDockComparison({requirementId:'R',profileId:'P',
  resolveArtifact:id=>({hash:'hash',path:id}),
  get:async path=>{
    if(path.startsWith('trace-dock-sources/')){
      const start=Number(new URLSearchParams(path.split('?')[1]).get('start'))
      return {total:2,items:[{anchor:anchor('S'+start,'SPEC')}]}
    }
    return {total:path.includes('state=approved')?1:0,items:path.includes('state=approved')?[{owner:'R',trace,anchor:anchor('A','RTL')}]:[]}
  }})
assert.equal(result.pairs.length,2)
assert.deepEqual(result.pairs.map(p=>p.spec.id),['S0','S1'])
assert.ok(result.pairs.every(p=>p.association==='requirement'))

const chunks=[]
for await(const page of comparisonDockPages({requirementId:'R',profileId:'P',pageSize:1,
  resolveArtifact:id=>({hash:'hash',path:id}),
  get:async path=>{
    if(path.startsWith('trace-dock-sources/')){
      const start=Number(new URLSearchParams(path.split('?')[1]).get('start'))
      return {total:2,items:[{anchor:anchor('S'+start,'SPEC')}]}
    }
    return {total:path.includes('state=approved')?1:0,items:path.includes('state=approved')?[{owner:'R',trace,anchor:anchor('A','RTL')}]:[]}
  }}))chunks.push(page)
assert.deepEqual(chunks.flatMap(p=>p.pairs.map(x=>x.spec.id)),['S0','S1'])
assert.equal(chunks.at(-1).done,true)
