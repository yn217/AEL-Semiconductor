import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {createInteractionEditor} from '../viewer/features/operation-combination/interaction-editor.mjs'

class Element {
  constructor(tag){this.tag=tag;this.children=[];this.value='';this.style={};this.parentElement=null}
  set value(value){this._value=String(value)}
  get value(){return this._value}
  append(...nodes){for(const node of nodes){node.parentElement=this;this.children.push(node)}}
  replaceChildren(...nodes){this.children=[];this.append(...nodes)}
}
globalThis.document={createElement:tag=>new Element(tag)}
globalThis.alert=message=>{throw Error(message)}
const fixture=JSON.parse(readFileSync(new URL('./contracts/combination-schema-cases.json',import.meta.url)))
const records=fixture.cases.map(c=>c.record)
const record=records.find(r=>r?.kind==='InteractionCase')
const operations=Object.fromEntries(records.filter(r=>r?.kind==='OperationDefinition').map(r=>[r.id,r]))
const root=new Element('section'),label=new Element('label'),raw=new Element('textarea')
label.append(raw)
const editor=createInteractionEditor(root,raw)
editor.load(record,operations)
assert.deepEqual(editor.read(),record)
const form=root.children[1],tabs=form.children.find(node=>node.tag==='select')
tabs.value='expectations';tabs.onchange()
assert.deepEqual(editor.read(),record)
root.children[0].onclick()
assert.deepEqual(JSON.parse(raw.value),record)
root.children[0].onclick()
assert.deepEqual(editor.read(),record)
