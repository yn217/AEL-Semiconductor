import assert from 'node:assert/strict'
import {interactionLocation,createInteractionEditor} from '../viewer/features/operation-combination/interaction-editor.mjs'

assert.deepEqual(interactionLocation(' top / fifo ',' FIFO ',' rd_ptr '),
  {instancePath:['top','fifo'],componentRef:'FIFO',symbol:'rd_ptr'})
assert.throws(()=>interactionLocation('top','','rd_ptr'),/観測対象/)

class Element{
  constructor(tag){this.tag=tag;this.children=[];this.value='';this.style={}}
  set value(v){this._value=String(v)}
  get value(){return this._value}
  append(...items){this.children.push(...items)}
  replaceChildren(...items){this.children=items}
}
globalThis.document={createElement:tag=>new Element(tag)}
const root=new Element('section'),raw=new Element('textarea');raw.parentElement=new Element('label')
const editor=createInteractionEditor(root,raw)
const observable={instancePath:['top','fifo'],componentRef:'FIFO',symbol:'rd_ptr'}
editor.load({kind:'InteractionCase',title:'case',steps:[],initialConditions:[],occurrences:[],relations:[],
  resourceBindings:[],resourceRelations:[],expectations:[{id:'E',stepRef:'S',phase:'post',observable,
    expectation:{kind:'hold',sourceAnchorRefs:[]},obligationRefs:[]}]},{})
const form=root.children[1],tabs=form.children.find(n=>n.tag==='select')
tabs.value='expectations';tabs.onchange()
const symbol=form.children.find(n=>n.textContent==='信号名 ').children[0]
symbol.value='wr_ptr'
assert.equal(editor.read().expectations[0].observable.symbol,'wr_ptr')
