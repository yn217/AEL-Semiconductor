import assert from 'node:assert/strict'
import {createInteractionEditor} from '../viewer/features/operation-combination/interaction-editor.mjs'

class Element{
  constructor(tag){this.tag=tag;this.children=[];this.value='';this.style={}}
  append(...items){this.children.push(...items)}
  replaceChildren(...items){this.children=items}
}
globalThis.document={createElement:tag=>new Element(tag),createTextNode:text=>({text})}
const root=new Element('section'),raw=new Element('textarea');raw.parentElement=new Element('label')
const editor=createInteractionEditor(root,raw)
editor.load({kind:'InteractionCase',title:'case',steps:[{id:'S'}],initialConditions:[],
  occurrences:[{id:'A',operationId:'READ',phaseId:'start',stepRef:'S',resourceLabels:['R1']}],
  resourceBindings:[{label:'R1'},{label:'R2'}],resourceRelations:[],relations:[],expectations:[]},
  {READ:{phases:[{id:'start'}]}})
const form=root.children[1],tabs=form.children.find(n=>n.tag==='select')
tabs.value='occurrences';tabs.onchange()
const box=form.children.find(n=>n.tag==='fieldset')
const checks=box.children.filter(n=>n.tag==='label').map(n=>n.children[0])
assert.deepEqual(checks.map(n=>n.checked),[true,false])
checks[1].checked=true
assert.deepEqual(editor.read().occurrences[0].resourceLabels,['R1','R2'])
