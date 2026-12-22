import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {runInNewContext} from 'node:vm'

const app=readFileSync(new URL('../viewer/app/app.js',import.meta.url),'utf8')
const code=app.slice(app.indexOf('async function showHitPage()'),app.indexOf('// An explicit source-to-requirement'))
function fixture(pages){
  const calls=[],chosen=[],status={innerHTML:''}
  const context={AbortController,DOMException,URLSearchParams,performance,setTimeout,clearTimeout,
    snapshot:{windowed:true,lazyAnchors:true},browse:'/browse/',hitRange:{column:12,endColumn:18},
    hitArtifact:'ART-RTL',hitLine:7,hitAnchorOffset:0,hitOwnerOffset:0,hitAnchorPage:null,
    hitAnchorPageSize:64,hitOwnerPageSize:100,hitRequest:0,hitController:null,
    db:new Map([['REQ-A',{id:'REQ-A'}]]),known:new Map(),
    $:()=>status,button:(id)=>id,short:r=>r.id,chooseLinkedRequirement:r=>chosen.push(r.id),
    failedWindow:()=>{throw Error('unexpected failure')},
    fetch:async url=>{
      calls.push(url)
      const data=pages.shift()
      if(!data)throw Error('unexpected request')
      return {ok:true,status:200,json:async()=>data}
    }}
  runInNewContext(code,context)
  return {context,calls,chosen,status}
}
{
  const {context,calls,chosen}=fixture([{items:[{id:'ANC-A'}],total:1},{items:['REQ-A'],total:1}])
  await context.showHitPage()
  const query=new URL(calls[0],'http://local').searchParams
  assert.equal(query.get('column'),'12')
  assert.equal(query.get('endColumn'),'18')
  assert.equal(new URL(calls[1],'http://local').searchParams.get('ids'),'ANC-A')
  assert.deepEqual(chosen,['REQ-A'])
}
{
  const {context,calls,status}=fixture([{items:[],total:0}])
  await context.showHitPage()
  assert.equal(calls.length,1)
  assert.match(status.innerHTML,/関連要求なし/)
}
console.log('Source range trace: PASS')
