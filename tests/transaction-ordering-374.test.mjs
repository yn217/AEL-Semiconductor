import test from 'node:test'
import assert from 'node:assert/strict'
import {orderingItemsForAnchor,renderTransactionOrdering} from '../viewer/features/contracts/transaction-ordering-workbench.mjs'

const data={status:'available',items:[
  {id:'TX',profile:'P',orderingRules:[{sourceAnchors:['SPEC','RTL','PAT']},{sourceAnchors:['OTHER']}],
    result:{snapshot:'S',profile:'P',findings:[{kind:'violation',sourceAnchors:['RTL']},{kind:'unknown'}]}},
  {id:'TX2',profile:'P',orderingRules:[{sourceAnchors:['RTL']}],result:{snapshot:'S',profile:'P',findings:[]}}
]}

class Element {
  constructor(tag,doc){this.tag=tag;this.ownerDocument=doc;this.children=[];this.attrs={};this.textContent=''}
  append(...nodes){this.children.push(...nodes)}
  replaceChildren(){this.children=[]}
  setAttribute(k,v){this.attrs[k]=v}
}
const doc={createElement:tag=>new Element(tag,doc)}
function descendants(node){return [node,...node.children.flatMap(descendants)]}

test('51-AT-04 explicit anchors navigate forward and resolve back to their rows',()=>{
  const host=new Element('div',doc), jumps=[]
  renderTransactionOrdering(host,data,{snapshot:'S',profile:'P',onAnchor:id=>jumps.push(id)})
  const rtl=descendants(host).filter(n=>n.tag==='button'&&n.attrs['data-anchor']==='RTL')
  assert.equal(rtl.length,3)
  rtl[0].onclick()
  assert.deepEqual(jumps,['RTL'])
  assert.deepEqual(orderingItemsForAnchor(data,jumps[0]),[
    {itemId:'TX',kind:'rule',id:0},{itemId:'TX',kind:'finding',id:0},{itemId:'TX2',kind:'rule',id:0}
  ])
  assert.deepEqual(orderingItemsForAnchor(data,'missing'),[])
  assert.deepEqual(orderingItemsForAnchor(data,null),[])
})

test('51-AT-04 stale views expose no source navigation controls',()=>{
  const host=new Element('div',doc)
  renderTransactionOrdering(host,data,{snapshot:'S2',profile:'P'})
  assert.equal(descendants(host).filter(n=>n.tag==='button').length,0)
})
