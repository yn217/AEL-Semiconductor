import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {moveTargets} from '../viewer/features/contracts/memory-contract.mjs'
const fixture=JSON.parse(readFileSync(new URL('../examples/memory_sram/anchors.json',import.meta.url),'utf8'))
const ids=(id,links=fixture.links)=>moveTargets(id,fixture.anchors,links).map(a=>a.id)
assert.deepEqual(ids('A-MEM-SAME'),['A-RTL-READ','A-VP-SAME'])
assert.deepEqual(ids('A-RTL-READ'),['A-MEM-SAME'])
assert.deepEqual(ids('A-VP-SAME'),['A-MEM-SAME'])
assert.deepEqual(ids('A-MEM-SAME',[{from:'A-MEM-SAME',to:'missing'}]),[])

import {renderMemoryContract} from '../viewer/features/contracts/memory-contract.mjs'
class Element{
  constructor(tag,doc){this.tag=tag;this.ownerDocument=doc;this.dataset={};this.attrs={};this.children=[]}
  setAttribute(k,v){this.attrs[k]=v}
  append(...children){this.children.push(...children)}
  replaceChildren(...children){this.children=children}
  find(pred){return [...(pred(this)?[this]:[]),...this.children.flatMap(c=>c.find(pred))]}
}
const doc={createElement:tag=>new Element(tag,doc)}
for(const [from,to] of [['A-MEM-SAME','A-RTL-READ'],['A-RTL-READ','A-MEM-SAME'],['A-VP-SAME','A-MEM-SAME']]){
  const host=doc.createElement('main'),moved=[]
  renderMemoryContract(host,{status:'available',items:[{snapshot:'S',profile:'P',anchorRefs:[from],
    portCombinations:[],pre:[],post:[],reads:[],rows:[],notes:[]}]},
    {snapshot:'S',profile:'P',anchors:fixture.anchors,links:fixture.links},()=>{},[],a=>moved.push(a.id))
  const button=host.find(n=>n.attrs['data-target']===to)[0]
  assert.ok(button,from+' -> '+to)
  button.onclick()
  assert.deepEqual(moved,[to])
}
