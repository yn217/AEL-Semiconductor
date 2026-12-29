// Exercise the production scheduler with controlled timers and HTTP completion.
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import vm from 'node:vm'
import {createSourceRowCache,createTracePageCache,createRowGeometry} from '../viewer/rendering/trace-edges.mjs'
const app=readFileSync(new URL('../viewer/app/app.js',import.meta.url),'utf8')
const source=app.slice(app.indexOf('let remoteEdgeContext='),app.indexOf('const candidateState='))
let timerId=0,clip=0
const timers=new Map(), requests=[], emissions=[]
const view=(art)=>({art,first:1,rows:['row']})
const mounted=new Map([['rtl',view('RTL')],['spec',view('SPEC')]])
const context=vm.createContext({
  WeakMap,Map,AbortController,URLSearchParams,mounted,
  createSourceRowCache,createTracePageCache,createRowGeometry,
  CustomEvent:class {constructor(type,{detail}){this.type=type;this.detail=detail}},
  document:{addEventListener(){}},window:{addEventListener(){},dispatchEvent(event){emissions.push(event.detail)}},
  $:()=>({querySelectorAll:()=>[],getBoundingClientRect:()=>({})}),
  visibleLineWindow:(_,first)=>({first,last:first,clips:[[first,clip,100-clip]]}),
  setTimeout:fn=>{const id=++timerId;timers.set(id,fn);return id},
  clearTimeout:id=>timers.delete(id),
  clearTimeout:id=>timers.delete(id),
  fetch:(url,{signal})=>new Promise(resolve=>requests.push({url,signal,resolve})),
  browse:'/browse/'
})
vm.runInContext(source,context)
function runTimer(){
  assert.equal(timers.size,1)
  const [id,fn]=timers.entries().next().value
  timers.delete(id)
  return fn()
}
const call=code=>vm.runInContext(code,context)
call("setRemoteEdges({id:'REQ',artifact:'RTL',state:'approved'})")
const first=runTimer()
assert.equal(requests.length,1)
for(let i=2;i<=20;i++){mounted.get('rtl').first=i;call('queueRemoteEdges()')}
assert.equal(timers.size,0)
assert.equal(requests[0].signal.aborted,false)
// An obsolete overflowing viewport must not issue additional page requests.
requests[0].resolve({ok:true,text:async()=>JSON.stringify({groups:[],overflow:true})})
await first
assert.ok(!emissions.some(event=>event.edges?.overflow),"Do not publish a superseded viewport")
const second=runTimer()
assert.equal(requests.length,2)
assert.ok(requests[1].url.includes('first=20'))
call("setRemoteEdges({id:'OTHER',artifact:'RTL',state:'approved'})")
assert.equal(requests[1].signal.aborted,true)
requests[1].resolve({ok:true,text:async()=>JSON.stringify({groups:[],overflow:false,obsolete:true})})
await second
assert.ok(!emissions.some(event=>event.edges?.obsolete))
const third=runTimer()
requests.at(-1).resolve({ok:true,text:async()=>JSON.stringify({groups:[],overflow:false})})
await third
const before=emissions.length, requestCount=requests.length
clip=40
call('queueRemoteEdges()')
await runTimer()
assert.ok(emissions.length>before,'Wrapped text must resolve again within the same source line')
assert.equal(requests.length,requestCount,'Reuse the cached server page for the new clip')
console.log('Trace scheduling checks passed')
