import assert from 'node:assert/strict'
import {setupInspector} from '../viewer/components/inspector.mjs'

class Element {
  children=[]
  open=false
  setAttribute(){}
  append(...items){this.children.push(...items)}
  after(){}
  replaceChildren(...items){this.children=items}
  close(){this.open=false}
}
const body=new Element()
globalThis.document={body,createElement:()=>new Element()}
const inspector=setupInspector(new Element(),new Element(),{})
const requirement={id:'REQ-1'}
inspector.update(requirement,{},null,'snapshot-1')
const dialog=body.children[0]
dialog.open=true
dialog.append('old source')
inspector.update(requirement,{},null,'snapshot-1')
assert.equal(dialog.open,true)
inspector.update(requirement,{},null,'snapshot-2')
assert.equal(dialog.open,false)
assert.deepEqual(dialog.children,[])
