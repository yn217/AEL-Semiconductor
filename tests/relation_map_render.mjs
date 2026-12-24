import assert from 'node:assert/strict'
import {setupRelationMap} from '../viewer/features/spec-rtl/relation-map.js'

let scheduled, reads=0
class Element{
  constructor(tag){this.tag=tag;this.children=[];this.attrs={};this.offsetWidth=800;this.offsetHeight=400}
  append(...nodes){this.children.push(...nodes)}
  replaceChildren(...nodes){this.children=[...nodes]}
  setAttribute(k,v){this.attrs[k]=String(v)}
  getAttribute(k){return this.attrs[k]??null}
  getBoundingClientRect(){reads++;return {left:10,right:110,top:20,bottom:40}}
  querySelector(s){return this.parts?.[s]}
  showModal(){this.open=true}
  close(){this.open=false}
}
const dialog=new Element('dialog'),canvas=new Element('canvas'),svg=new Element('svg')
dialog.parts={'[data-close]':new Element('button'),'.relation-canvas':canvas,
  '[data-columns]':new Element('div'),'[data-note]':new Element('p')}
canvas.parts={svg}
globalThis.document={body:new Element('body'),createElement:tag=>tag==='dialog'?dialog:new Element(tag),
  createElementNS:(_,tag)=>new Element(tag)}
globalThis.window={addEventListener(){}}
let resize
globalThis.ResizeObserver=class{constructor(fn){resize=fn}observe(){}}
globalThis.requestAnimationFrame=fn=>{scheduled=fn;return 1}
const open=setupRelationMap()
open({requirement:{id:'REQ',title:'Requirement'},impact:{targets:[]},
  patterns:[{pattern:{id:'VP',title:'Pattern'},owner:'REQ'}],
  observed:()=>[{id:'ANC',artifact:'RTL',snapshot:{span:{startLine:1}}}],
  file:()=>({path:'rtl.sv'}),select:()=>{}})
scheduled()
assert.equal(svg.children.length,2)
const first=svg.children[0],second=svg.children[1]
assert.equal(reads,4) // canvas, requirement, pattern, checker
reads=0
resize();scheduled()
assert.equal(reads,4)
assert.equal(svg.children[0],first)
assert.equal(svg.children[1],second)
// Reopening builds a new graph.
const openAgain=setupRelationMap()
openAgain({requirement:{id:'REQ',title:'Requirement'},impact:{targets:[]},
  patterns:[],observed:()=>[],file:()=>null,select:()=>{}})
scheduled()
assert.equal(svg.children.length,0)
resize();scheduled()
assert.equal(svg.children.length,0)
assert.ok(first.getAttribute('d'));assert.ok(second.getAttribute('d'))

// The map keeps only ten RTL cards mounted and retrieves later remote pages.
for(const name of ['[data-pages]','[data-prev]','[data-next]','[data-position]'])dialog.parts[name]=new Element(name)
const target=i=>({anchor:{id:'A'+i,valid:true,artifact:'RTL',snapshot:{span:{startLine:i+1}}},refs:[]})
const calls=[]
open({requirement:{id:'REQ',title:'Requirement'},impact:{remoteId:'I',offset:0,targetCount:105,
  targets:Array.from({length:100},(_,i)=>target(i))},patterns:[],observed:()=>[],file:()=>null,select:()=>{},
  fetchTargets:async start=>{calls.push(start);const offset=Math.floor(start/100)*100
    return {offset,targets:Array.from({length:Math.min(100,105-offset)},(_,i)=>target(offset+i))}}})
const next=dialog.parts['[data-next]'],prev=dialog.parts['[data-prev]']
assert.equal(dialog.parts['[data-position]'].textContent,'1–10 / 105')
for(let i=0;i<10;i++)await next.onclick()
await Promise.resolve()
assert.deepEqual(calls,[100])
assert.equal(dialog.parts['[data-position]'].textContent,'101–105 / 105')
assert.equal(next.disabled,true)
await prev.onclick()
assert.equal(dialog.parts['[data-position]'].textContent,'91–100 / 105')

for(const name of ['[data-pattern-pages]','[data-owner]','[data-pattern-prev]','[data-pattern-next]','[data-pattern-position]'])
  dialog.parts[name]=new Element(name)
const patternCalls=[]
open({requirement:{id:'REQ',title:'Requirement'},patternOwners:[{id:'REQ'},{id:'CHILD'}],
  impact:{targets:[]},patterns:[],observed:()=>[],file:()=>null,select:()=>{},
  fetchPatterns:async(owner,start)=>{patternCalls.push([owner,start]);const offset=Math.floor(start/20)*20
    return {owner,offset,total:23,items:Array.from({length:Math.min(20,23-offset)},(_,i)=>({id:'P'+(offset+i),title:'Pattern'}))}}})
await Promise.resolve();await Promise.resolve()
assert.equal(dialog.parts['[data-pattern-position]'].textContent,'1–4 / 23')
for(let i=0;i<5;i++)await dialog.parts['[data-pattern-next]'].onclick()
assert.equal(dialog.parts['[data-pattern-position]'].textContent,'21–23 / 23')
assert.deepEqual(patternCalls,[['REQ',0],['REQ',20]])
dialog.parts['[data-owner]'].value='CHILD'
dialog.parts['[data-owner]'].onchange()
await Promise.resolve();await Promise.resolve()
assert.deepEqual(patternCalls.at(-1),['CHILD',0])

for(const name of ['[data-check-pages]','[data-check-pattern]','[data-check-field]','[data-field-prev]',
  '[data-field-next]','[data-check-prev]','[data-check-next]','[data-check-position]'])dialog.parts[name]=new Element(name)
const checkCalls=[]
open({requirement:{id:'REQ'},impact:{targets:[]},patterns:[],observed:()=>[],file:()=>null,select:()=>{},
  fetchPatterns:async owner=>({owner,offset:0,total:1,items:[{id:'P',expected:[{id:'CP-01'},{id:'CP-02'}]}]}),
  fetchChecks:async(id,field,start)=>{checkCalls.push([id,field,start]);return {total:12,items:[]}}})
for(let i=0;i<5;i++)await Promise.resolve()
assert.deepEqual(checkCalls[0],['P','CP-01',0])
await dialog.parts['[data-check-next]'].onclick()
assert.deepEqual(checkCalls.at(-1),['P','CP-01',10])
dialog.parts['[data-check-field]'].value='CP-02'
dialog.parts['[data-check-field]'].onchange()
assert.deepEqual(checkCalls.at(-1),['P','CP-02',0])
