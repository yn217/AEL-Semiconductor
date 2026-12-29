import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {runInNewContext} from 'node:vm'

const source=readFileSync(new URL('../viewer/app/app.js',import.meta.url),'utf8')
const navigation=source.slice(source.indexOf('async function navigateRelated('),source.indexOf('async function navigateVerification('))
const anchor=id=>({id,valid:true,artifact:'RTL'})
function fixture(impact,fetch=()=>{throw Error('unexpected fetch')}){
  const calls=[],notice={textContent:'',contains:()=>false}
  const context={AbortController,URLSearchParams,candidatePreview:false,document:{activeElement:null},Promise,setTimeout,fetch,browse:'/browse/',relatedNavigation:null,
    current:{id:'REQ'},pinned:null,rightKind:'rtl',lastJump:null,
    implementation:()=>impact,db:new Map([['RTL',{artifactKind:'rtl'}]]),
    $:()=>notice,linkBar:()=>'',setMobilePane:()=>{},render:a=>calls.push(a)}
  runInNewContext(navigation,context)
  return {context,calls,notice}
}
{
  const first=anchor('A'),later=anchor('B'),requests=[]
  const {context,calls}=fixture({remoteId:'REQ',offset:100,targetCount:101,targets:[{anchor:later}]},
    async url=>{requests.push(url);return {ok:true,json:async()=>url.includes('impact-step/')?{anchor:first,offset:0}:{targets:[{anchor:first}]}}})
  await context.navigateRelated(1,true)
  assert.deepEqual(requests,['/browse/impact-step/REQ?direction=1&state=all','/browse/impact/REQ?start=0'])
  assert.equal(calls[0],first)
}
{
  const {context,calls}=fixture({targets:[...Array(1024).fill({anchor:{valid:false}}),{anchor:anchor('A')}]})
  const pending=context.navigateRelated(1,true)
  context.relatedNavigation.abort()
  await pending
  assert.equal(calls.length,0)
}
{
  const {context,calls,notice}=fixture({targets:[{anchor:{valid:false}}]})
  await context.navigateRelated(1,true)
  assert.equal(calls.length,1)
  assert.match(notice.textContent,/解決済み/)
}
console.log('related navigation checks passed')
