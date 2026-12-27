import assert from 'node:assert/strict'
import {orderingView} from '../viewer/features/waveform/transaction-ordering.mjs'
const res={snapshot:'s1',profile:'p',timeline:{A:[{seq:1,kind:'accept'}]},outstandingSet:['A#0.1'],
  findings:[{kind:'duplicate-response',id:'A'},{kind:'unknown',id:'B'}]}
assert.equal(orderingView(null).state,'unknown')
assert.equal(orderingView(res,{snapshot:'s2',profile:'p'}).state,'stale')
assert.equal(orderingView(res,{snapshot:'s1',profile:'q'}).state,'stale')
assert.equal(orderingView(res,{snapshot:'s1',profile:'p'}).state,'unknown')
assert.equal(orderingView({...res,findings:[]}).state,'ok')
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
renderOrdering(root,{result:res,comparison:{state:'compared',match:[{}],coreOnly:[],reportOnly:[{}]}},{snapshot:'s1',profile:'p'})
assert.ok(texts(root).some(t=>t.includes('一致 1 / Coreのみ 0 / 報告のみ 1')))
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
assert.deepEqual(JSON.parse(root.dataset.selected),{id:'A',anchor:{file:'spec.md',line:10},snapshot:'s1',profile:'p'})
const timeline=root.children.find(c=>c.dataset.table==='timeline')
timeline.children[0].onclick()
assert.deepEqual(JSON.parse(root.dataset.selected),{id:'A',anchor:null,snapshot:'s1',profile:'p'})
renderOrdering(root,{result:res,orderingRules:[{scope:'same-id',relation:'in-order',exceptions:[]},{scope:'different-id',relation:'free'}]},{snapshot:'s1',profile:'p'})
const rules=root.children.find(c=>c.dataset.table==='rules')
assert.deepEqual(rules.children.map(li=>li.textContent),['same-id: in-order / 例外なし','different-id: free / 例外の記載なし(未判定)'])
console.log('ok')
