import assert from 'node:assert/strict'
import test from 'node:test'
import {mountSignalDataflowView} from '../viewer/features/waveform/signal-dataflow-view.mjs'

class El{
  constructor(tag){this.tagName=tag;this.children=[];this.attrs={};this._text=''}
  setAttribute(k,v){this.attrs[k]=String(v)}
  getAttribute(k){return k in this.attrs?this.attrs[k]:null}
  set textContent(v){this.children=[];this._text=String(v)}
  get textContent(){return this._text+this.children.map(c=>c.textContent).join('')}
  append(...n){this.children.push(...n)}
  replaceChildren(...n){this.children=n;this._text=''}
  *walk(){for(const c of this.children){yield c;yield* c.walk()}}
  all(attr){return [...this.walk()].filter(n=>attr in n.attrs)}
}
const doc={createElement:t=>new El(t)}
const diagram={nodes:[{endpoint:'a'},{endpoint:'b'}],edges:[{id:'E1',from:'a',to:'b'}]}
const dep=(ref,f,t,extra={})=>({dependencyRef:ref,fromEndpoint:f,toEndpoint:t,kind:'data',certainty:'exact',...extra})
const mount=(path,over={})=>{
  const root=new El('section')
  const r=mountSignalDataflowView({root,doc,diagram,path,snapshotId:'S1',profileId:'P',...over})
  return {root,r}
}

test('unsupported endpoints are listed and not drawn as highlights',()=>{
  const {root}=mount({snapshotId:'S1',profileId:'P',edges:[dep('D1','a','b'),dep('D2','b','zz')]})
  assert.equal(root.getAttribute('data-state'),'ready')
  assert.equal(root.all('data-highlight-edge').length,1)
  const un=root.all('data-unsupported')
  assert.equal(un.length,1)
  assert.equal(un[0].getAttribute('data-unsupported'),'D2')
  assert.equal(un[0].getAttribute('data-reason'),'endpoint-not-in-diagram')
  assert.ok(un[0].textContent.includes('未対応'))
})

test('nothing unsupported yields an empty list, no invented entries',()=>{
  const {root}=mount({edges:[dep('D1','a','b')]})
  assert.equal(root.all('data-unsupported').length,0)
})

test('large unsupported lists and operation logs remain navigable in bounded pages',()=>{
  const {root}=mount({edges:Array.from({length:205},(_,i)=>dep('D'+i,'a','missing'+i))},
    {operationLog:Array.from({length:205},(_,i)=>'operation '+i)})
  const list=root.all('data-unsupported-list')[0], log=root.all('data-operation-log')[0]
  assert.equal(root.all('data-unsupported').length,100)
  const next=list.children.at(-1).children[0].children[2]
  next.onclick()
  assert.equal(list.children[0].getAttribute('data-unsupported'),'D100')
  list.children.at(-1).children[0].children[2].onclick()
  assert.equal(list.children.length,6)
  assert.equal(list.children[0].getAttribute('data-unsupported'),'D200')
  assert.equal(log.children.length,101)
})

test('editor connection is shown as pending',()=>{
  const {root}=mount({edges:[]})
  const c=root.all('data-editor-connection')[0]
  assert.equal(c.getAttribute('data-editor-connection'),'pending')
  assert.ok(c.textContent.includes('未接続'))
  assert.equal(root.getAttribute('data-state'),'empty')
})

test('unknown kind/certainty render as 未判定, never as a concrete value',()=>{
  const {root}=mount({edges:[dep('D1','a','b',{kind:'weird',certainty:'maybe'}),dep('D2','b','zz',{kind:'x',certainty:'?'})]})
  const h=root.all('data-highlight-edge')[0]
  assert.equal(h.getAttribute('data-certainty'),'unknown')
  assert.ok(h.textContent.includes('未判定'))
  assert.ok(!h.textContent.includes('exact')&&!h.textContent.includes('maybe')&&!h.textContent.includes('weird'))
  const u=root.all('data-unsupported')[0]
  assert.equal(u.getAttribute('data-certainty'),'unknown')
  assert.ok(u.textContent.includes('未判定'))
})

test('missing certainty is 未判定',()=>{
  const {root}=mount({edges:[{dependencyRef:'D',fromEndpoint:'a',toEndpoint:'b'}]})
  assert.ok(root.all('data-highlight-edge')[0].textContent.includes('未判定'))
})

test('snapshot or profile mismatch shows stale and draws no path',()=>{
  for(const path of [{snapshotId:'S0',profileId:'P',edges:[dep('D1','a','b')]},
                     {snapshotId:'S1',profileId:'Q',edges:[dep('D1','a','b')]}]){
    const {root,r}=mount(path)
    assert.equal(r.state,'stale')
    assert.equal(root.getAttribute('data-state'),'stale')
    assert.equal(root.all('data-highlight-edge').length,0)
    assert.equal(root.all('data-unsupported').length,0)
    assert.equal(root.all('data-stale').length,1)
  }
})

test('diagram is not mutated',()=>{
  const before=JSON.stringify(diagram)
  mount({edges:[dep('D1','a','b'),dep('D2','a','q')]})
  assert.equal(JSON.stringify(diagram),before)
})

test('Core endpoints match existing diagram signals without inventing edges',()=>{
  const ep=signalRef=>({instanceRef:'u0',signalRef,range:[0,3]})
  const diagram={nodes:[{endpoint:'u0.a'},{endpoint:'u0.b'}],
    edges:[{id:'wire',from:ep('a'),to:ep('b')}]}
  const {root}=mount({status:'partial',edges:[
    dep('D1',ep('a'),ep('b'),{guardRefs:['sel']}),
    dep('D2',ep('b'),ep('missing'))]}, {diagram})
  assert.equal(root.getAttribute('data-state'),'partial')
  assert.equal(root.all('data-highlight-edge')[0].getAttribute('data-highlight-edge'),'wire')
  assert.ok(root.all('data-highlight-edge')[0].textContent.includes('選択状態は未判定'))
  assert.ok(root.all('data-unsupported')[0].textContent.includes('u0.missing'))
})
