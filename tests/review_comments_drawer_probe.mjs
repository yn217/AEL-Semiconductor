import assert from 'node:assert/strict'
import {setupReviewComments} from '../viewer/features/gap-review/review-comments.mjs'

class Element {
  constructor(tag){this.tag=tag;this.children=[];this.attrs={};this.style={};this.hidden=false;this.value='';this.textContent=''}
  setAttribute(k,v){this.attrs[k]=v}
  append(...nodes){this.children.push(...nodes)}
  replaceChildren(...nodes){this.children=nodes}
  click(){return this.onclick?.()}
  *walk(){for(const n of this.children){yield n;yield* n.walk()}}
}
globalThis.document={body:new Element('body'),createElement:t=>new Element(t)}
const button=new Element('button'), compare=new Element('main');compare.scrollTop=57
const snapshot={snapshotId:'S',profileId:'P',session:'token'}
const thread={id:'T',revision:1,baseSnapshotId:'S',profileId:'P',targetRefs:['R'],anchorRefs:['A'],status:'open',
  comments:[{id:'C',actorId:'alice',createdAt:'now',body:'text',revision:1}],historyRefs:[]}
let calls=[],pending=null, jumps=[]
const request=async(url,opts)=>{
  calls.push({url,opts})
  if(opts.method==='POST')return {ok:false,status:409}
  if(pending)return pending
  return {ok:true,json:async()=>({snapshotId:'S',profileId:'P',threads:[thread]})}
}
setupReviewComments(button,{request,snapshot,getSelection:()=>({anchorRefs:['A'],targetRefs:['R']}),openAnchor:(...a)=>jumps.push(a)})
const drawer=document.body.children[0], flush=()=>new Promise(r=>setTimeout(r,0))
button.click();await flush()
assert.equal(drawer.hidden,false);assert.equal(compare.scrollTop,57)
const find=text=>[...drawer.walk()].find(n=>n.textContent===text)
find('原文へ · A').click();assert.deepEqual(jumps,[['A','S']])
const inputs=[...drawer.walk()].filter(n=>n.tag==='input'||n.tag==='textarea')
inputs[0].value='alice';inputs[0].oninput();inputs[1].value='draft';inputs[1].oninput()
find('返信').click();await flush();await flush()
assert.equal([...drawer.walk()].find(n=>n.tag==='textarea').value,'draft')
assert.equal(JSON.parse(calls.find(c=>c.opts.method==='POST').opts.body).expectedRevision,1)
let finish;pending=new Promise(r=>finish=r);button.click();button.click();button.click()
finish({ok:true,json:async()=>({snapshotId:'wrong',profileId:'P',threads:[]})});await flush()
assert.equal(drawer.hidden,true);assert.equal(compare.scrollTop,57)
console.log(JSON.stringify({position:true,navigation:true,conflict:true,lateDiscard:true}))
