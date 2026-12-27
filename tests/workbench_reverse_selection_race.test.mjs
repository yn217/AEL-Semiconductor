import assert from 'node:assert/strict'
import test from 'node:test'
import {readFileSync} from 'node:fs'
import {runInNewContext} from 'node:vm'
import {createSelectionLookup} from '../viewer/features/spec-rtl/source-window.mjs'

const source=readFileSync(new URL('../viewer/app/app.js',import.meta.url),'utf8').replace(/\r\n/g,'\n')
function section(start,end){
  const a=source.indexOf(start),b=source.indexOf(end,a+start.length)
  assert.ok(a>=0&&b>a)
  return source.slice(a,b)
}
function element(){return {children:[],replaceChildren(...nodes){this.children=nodes}}}
function setup(){
  const pending=[], row=element(), owners={}, notice={}, chosen=[]
  const selectionElement=(parent,tag,text)=>{
    const node=Object.assign(element(),{tag,text})
    parent.children.push(node)
    return node
  }
  const code=section('        let list=null\n        const ownerLookup=', '        owners.onclick=()=>showOwners()')
  const vm=runInNewContext(`
    const controller=new AbortController(), item={id:'A'}, range={}, browse='/api/'
    const snapshot={windowed:true}, loaded=new Set(), known=new Map(), db=new Map()
    ${code}
    ({showOwners,stop:()=>controller.abort()})
  `,{AbortSignal,AbortController,URLSearchParams,createSelectionLookup,selectionElement,row,owners,
    $:()=>notice,fetch:(url,{signal})=>new Promise(resolve=>pending.push({url,signal,resolve})),
    chooseSelectionTarget:x=>chosen.push(x),fetchWindow:async()=>{}})
  function release(i,ok=true){pending[i].resolve({ok,json:async()=>({items:['REQ-'+i],total:500})})}
  return {...vm,pending,row,owners,notice,chosen,release}
}

for(const mixed of [false,true]) test(`100 reverse-batch responses in reverse order, mixed=${mixed}`,async()=>{
  const s=setup(), calls=[]
  for(let i=0;i<100;i++)calls.push(s.showOwners(i*20))
  assert.ok(s.pending.slice(0,99).every(r=>r.signal.aborted))
  for(let i=99;i>=0;i--)s.release(i,!mixed||i===99||i%2===0)
  await Promise.all(calls)
  assert.equal(s.row.children[0].children[0].text,'REQ-99')
  assert.equal(s.owners.disabled,false)
  assert.deepEqual(s.chosen,[])
})

test('closing selection suppresses late reverse-batch errors',async()=>{
  const s=setup(), pending=s.showOwners()
  s.stop();s.release(0,false);await pending
  assert.equal(s.row.children.length,0)
})

test('a superseded selection cannot publish a waiting notice',async()=>{
  const code=section('async function fetchSelectionResult(', 'async function showHitPage()')
  let release, waits=0
  const fetchResult=runInNewContext(`(${code.trim()})`,{
    browse:'/api/',performance,DOMException,setTimeout,clearTimeout,
    fetch:()=>new Promise(resolve=>{release=resolve})
  })
  const controller=new AbortController()
  const pending=fetchResult('reverse-selection','',controller.signal,()=>waits++)
  controller.abort();release({status:202})
  await assert.rejects(pending,{name:'AbortError'})
  assert.equal(waits,0)
})
