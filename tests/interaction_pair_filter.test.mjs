import test from 'node:test'
import assert from 'node:assert/strict'
import {setupInteractionPreview} from '../viewer/features/operation-combination/interaction-preview.mjs'

// Minimal DOM for exercising the dialog's asynchronous selection state.
class Element {
  constructor(tag){this.tag=tag;this.children=[];this.dataset={};this.attributes={};this.textContent=''}
  set innerHTML(html){
    this.parts=new Map([...html.matchAll(/data-([a-z-]+)/g)].map(([,key])=>[key,new Element(key)]))
  }
  append(...items){this.children.push(...items)}
  replaceChildren(...items){this.children=items}
  get firstChild(){return this.children[0]}
  setAttribute(key,value){this.attributes[key]=value}
  querySelector(selector){
    if(selector==='[role=status]')return this.status??=new Element('status')
    const named=selector.match(/data-([a-z-]+)/)
    return named?this.parts.get(named[1]):new Element(selector)
  }
  after(){}
  querySelectorAll(){
    const visit=node=>[...(node.dataset.left?[node]:[]),...node.children.flatMap(visit)]
    return this.children.flatMap(visit)
  }
  showModal(){}
  addEventListener(){}
}

test('changing the gap filter preserves the selected operation pair',async()=>{
  const previous=globalThis.document
  const body=new Element('body')
  globalThis.document={body,createElement:tag=>new Element(tag),getElementById:()=>null}
  try{
    const button=new Element('button'),requests=[]
    const request=async url=>{
      const q=new URL(url,'http://localhost').searchParams
      requests.push(Object.fromEntries(q))
      const common={snapshotId:'S',previewDigest:'D'}
      const data=q.has('left')?{...common,total:1,next:null,cases:[{id:'C',title:'case',gaps:['missing_value']}]}:
        {...common,title:'preview',rows:['READ'],columns:['WRITE'],relationKinds:['same_edge'],
          total:1,cells:[{left:'READ',right:'WRITE',count:1,
            breakdown:{undefined:0,basisUnconfirmed:0,conflict:0,unassigned:1}}]}
      return {ok:true,json:async()=>data}
    }
    setupInteractionPreview(button,{request,snapshot:{snapshotId:'S'}})
    const dialog=body.firstChild, part=key=>dialog.querySelector('[data-'+key+']')
    const flush=()=>new Promise(resolve=>setImmediate(resolve))
    button.onclick();await flush()
    const cell=()=>part('matrix').querySelectorAll()[0]
    cell().onclick();await flush()
    assert.equal(cell().attributes['aria-pressed'],'true')
    part('gaps').onchange({target:{checked:true}});await flush()
    assert.equal(requests.at(-1).left,'READ')
    assert.equal(requests.at(-1).right,'WRITE')
    assert.equal(requests.at(-1).gaps,'1')
    assert.equal(cell().attributes['aria-pressed'],'true')
    part('gaps').onchange({target:{checked:false}});await flush()
    assert.equal(requests.at(-1).gaps,undefined)
    assert.equal(cell().attributes['aria-pressed'],'true')
  }finally{globalThis.document=previous}
})
