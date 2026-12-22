import assert from 'node:assert/strict'
import {reconcileSourceRows} from '../viewer/features/spec-rtl/source-window.mjs'

class Row {
  parent=null
  removals=0
  get nextElementSibling(){
    const children=this.parent?.children||[]
    return children[children.indexOf(this)+1]||null
  }
  remove(){
    if(!this.parent)return
    const children=this.parent.children
    children.splice(children.indexOf(this),1)
    this.parent=null
    this.removals++
  }
}
class Pane {
  children=[]
  get firstElementChild(){return this.children[0]||null}
  insertBefore(node,reference){
    node.remove()
    const index=reference?this.children.indexOf(reference):this.children.length
    assert.ok(index>=0)
    this.children.splice(index,0,node)
    node.parent=this
  }
}
const pane=new Pane(), [header,a,b,c,d,e]=Array.from({length:6},()=>new Row())
for(const row of [header,a,b,c])pane.insertBefore(row,null)
reconcileSourceRows(pane,[header,b,c,d])
assert.deepEqual(pane.children,[header,b,c,d])
assert.equal(a.removals,1)
assert.equal(b.removals,0)
assert.equal(c.removals,0)
reconcileSourceRows(pane,[header,e,b,c])
assert.deepEqual(pane.children,[header,e,b,c])
assert.equal(b.removals,0)
assert.equal(c.removals,0)
