import assert from 'node:assert/strict'
import {orderingView,compareReports} from '../viewer/features/waveform/transaction-ordering.mjs'
const res={snapshot:'s1',profile:'p',timeline:{A:[{seq:1,kind:'accept'}]},outstandingSet:['A#0.1'],
  findings:[{kind:'duplicate-response',id:'A'},{kind:'unknown',id:'B'}]}
assert.equal(orderingView(null).state,'unknown')
assert.equal(orderingView(res,{snapshot:'s2',profile:'p'}).state,'stale')
assert.equal(orderingView(res,{snapshot:'s1',profile:'p'}).state,'unknown')
assert.equal(orderingView({...res,findings:[]}).state,'ok')
assert.equal(compareReports(res,null).state,'unknown')
const c=compareReports(res,[{kind:'duplicate-response',id:'A'},{kind:'extra-response',id:'C'}])
assert.deepEqual(c.match,['A:duplicate-response'])
assert.deepEqual(c.reportOnly,['C:extra-response'])
class El{constructor(t){this.tag=t;this.children=[];this.dataset={};this.attrs={};this.textContent=''}
  append(...c){this.children.push(...c)}replaceChildren(){this.children=[]}setAttribute(k,v){this.attrs[k]=v}}
globalThis.document={createElement:t=>new El(t)}
const texts=el=>[el.textContent,...el.children.flatMap(texts)]
const {renderOrdering}=await import('../viewer/features/waveform/transaction-ordering.mjs')
const root=new El('div')
renderOrdering(root,{result:res,report:null},{snapshot:'s1',profile:'p'})
assert.equal(root.children[0].dataset.state,'unknown')
assert.ok(texts(root).some(t=>t.includes('A: accept@1')))
assert.ok(texts(root).some(t=>t.includes('未完了: A#0.1')))
assert.ok(texts(root).some(t=>t.includes('比較: 未判定')))
renderOrdering(root,{result:res,report:null},{snapshot:'s2',profile:'p'})
assert.equal(root.children.length,1)
assert.equal(root.children[0].dataset.state,'stale')
const jumps=[]
const anchored={...res,findings:[{kind:'same-id-order-violation',id:'A',reason:'r',sourceAnchors:[{file:'spec.md',line:10}]},{kind:'duplicate-response',id:'A',reason:'r'}]}
renderOrdering(root,{result:anchored,report:null},{snapshot:'s1',profile:'p'},a=>jumps.push(a))
const findList=root.children.find(c=>c.dataset.table==='findings')
const btns=findList.children.flatMap(li=>li.children.filter(c=>c.tag==='button'))
assert.equal(btns.length,1)
assert.equal(btns[0].dataset.anchorLine,'10')
btns[0].onclick()
assert.deepEqual(jumps,[{file:'spec.md',line:10}])
console.log('ok')
