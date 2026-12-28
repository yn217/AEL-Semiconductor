import test from 'node:test'
import assert from 'node:assert/strict'
import {renderReferenceLinks} from '../viewer/features/verification-plan/reference-scoreboard.mjs'

class Element{
  constructor(tag){this.tag=tag;this.children=[];this.attrs={};this.style={};this.dataset={};this.scrollTop=0;this.scrollLeft=0}
  append(...nodes){this.children.push(...nodes)}
  before(node){this.beforeNode=node}
  replaceChildren(...nodes){this.children=nodes}
  setAttribute(key,value){this.attrs[key]=value}
  removeAttribute(key){delete this.attrs[key]}
  focus(){this.focused=true}
}

test('linked records navigate in both directions and restore previous selection',()=>{
  globalThis.document={createElement:tag=>new Element(tag)}
  try{
    const host=new Element('div')
    renderReferenceLinks(host,{entries:[
      {id:'F',kind:'formula',label:'guard',links:['M']},
      {id:'M',kind:'monitor',label:'sample',links:['F']}
    ],dangling:[],excluded:[]})
    const section=host.children[0]
    const [,back,formula,monitor,detail]=section.children
    formula.onclick()
    assert.equal(formula.attrs['aria-current'],'true')
    const panes=detail.children[0]
    panes.children[0].scrollTop=17
    panes.children[1].children[0].onclick()
    assert.equal(monitor.attrs['aria-current'],'true')
    back.onclick()
    assert.equal(formula.attrs['aria-current'],'true')
    assert.equal(detail.children[0].children[0].scrollTop,17)
    assert.equal(back.disabled,true)
  }finally{delete globalThis.document}
})

test('source navigation is explicit and unresolved anchors remain visible',async()=>{
  globalThis.document={createElement:tag=>new Element(tag)}
  try{
    const host=new Element('div'), opened=[]
    renderReferenceLinks(host,{entries:[{id:'A1',kind:'source',label:'guard',links:[]}]},
      {openAnchor:async id=>{opened.push(id);return false}})
    const [, , source, detail]=host.children[0].children
    source.onclick()
    assert.deepEqual(opened,[])
    const current=detail.children[0].children[0]
    const [,open,status]=current.children
    await open.onclick()
    assert.deepEqual(opened,['A1'])
    assert.match(status.textContent,/解決できません/)
  }finally{delete globalThis.document}
})
