import assert from 'node:assert/strict'
import {parseStimulusLiteral,stimulusField} from '../viewer/features/operation-combination/interaction-legacy-editor.mjs'

class Element{
  constructor(tag){this.tag=tag;this.children=[];this.value=''}
  append(...items){this.children.push(...items)}
}
globalThis.document={createElement:tag=>new Element(tag)}
assert.deepEqual(parseStimulusLiteral('bool','false'),{type:'bool',value:false})
assert.deepEqual(parseStimulusLiteral('integer','-12'),{type:'integer',value:'-12'})
assert.throws(()=>parseStimulusLiteral('bits','102'))
const form=new Element('form'),value=[{id:'ST-1',observable:{instancePath:['top','fifo'],componentRef:'FIFO',symbol:'rd_en'},
  phase:'sample',value:{type:'bool',value:true}}]
const read=stimulusField(form,value,true)
assert.deepEqual(read(),value)
const row=form.children[0].children[1]
const inputs=row.children.filter(n=>n.tag==='label').map(n=>n.children[0])
inputs.at(-1).value='false'
assert.equal(read()[0].value.value,false)
row.children.at(-1).onclick()
assert.deepEqual(read(),[])
const legacy=new Element('form'),readLegacy=stimulusField(legacy,{wr_en:'1'})
assert.deepEqual(readLegacy(),{wr_en:'1'})
