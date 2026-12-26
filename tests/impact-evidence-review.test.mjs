import test from 'node:test'
import assert from 'node:assert/strict'
import {createImpactEvidenceReview,impactEvidencePayload,impactEvidenceBindingPreview} from '../viewer/features/spec-rtl/impact-evidence-review.mjs'

class Element {
  constructor(tag){this.tag=tag;this.children=[];this.events={};this.nodes={};this.value='';this.checked=false;this.dataset={}}
  setAttribute(){}
  set innerHTML(html){
    for(const match of html.matchAll(/data-([a-z-]+)(?:="([^"]*)")?/g)){
      if(match[1]==='decision'){
        const b=new Element('button');b.dataset.decision=match[2]
        ;(this.nodes.decisions??=[]).push(b)
      }else this.nodes[match[1]]=new Element(match[1])
    }
  }
  querySelector(s){return this.nodes[s.slice(6,-1)]}
  querySelectorAll(){return this.nodes.decisions||[]}
  append(...items){this.children.push(...items)}
  replaceChildren(...items){this.children=items}
  addEventListener(name,fn){(this.events[name]??=[]).push(fn)}
  fire(name,event={}){return Promise.all((this.events[name]||[]).map(fn=>fn({target:this,preventDefault(){},...event})))}
}
const tick=()=>new Promise(resolve=>setImmediate(resolve))
const response=(data,status=200)=>({ok:status>=200&&status<300,status,json:async()=>data})
const basis={projection:'a',assumptions:'b',checker:'c',stimulus:'d',toolPolicy:'e',dependencyClosure:'f'}

test('payload binds snapshot, version, reviewer and explicit proof',()=>{
  const result=impactEvidencePayload({snapshot:'new',baseline:'old',run:'R',bindingDigest:'digest',reviewVersion:4},
    {actor:' person ',reason:' reason ',decision:'approved',basis,inputChangeBasis:{specDigest:'proof'},
      dependencyComplete:true,unresolvedScope:'',frontier:''},'id')
  assert.equal(result.expectedVersion,4)
  assert.equal(result.expectedDigest,'digest')
  assert.equal(result.actor,'person')
  assert.deepEqual(result.basis,basis)
  assert.deepEqual(result.unresolvedScope,[])
})

test('dependency preview is bounded and reports full counts',()=>{
  const records=Object.fromEntries(Array.from({length:1000},(_,i)=>['R'+i,{recordDigest:'x'}]))
  const preview=impactEvidenceBindingPreview({binding:{scope:{checkpoints:Array(1000).fill(['P','C'])},
    dependencySet:{records,evidenceArtifacts:records}}})
  assert.equal(preview.dependencies.count,1000)
  assert.equal(Object.keys(preview.dependencies.preview).length,20)
  assert.equal(preview.checkpoints.preview.length,20)
  assert.equal(Object.keys(preview.evidenceArtifacts.preview).length,20)
})

test('failed save retries with same ID and conflict requires reload',async()=>{
  const original=globalThis.document
  globalThis.document={createElement:tag=>new Element(tag),createTextNode:text=>({text})}
  try{
    const posts=[]
    let gets=0
    const request=async(url,options={})=>{
      if(options.method==='POST'){
        posts.push(JSON.parse(options.body))
        if(posts.length===1)throw Error('network')
        return response({message:'conflict'},409)
      }
      gets++
      assert.match(url,/baseline=old/)
      return response({data:{applicability:'REUSE_CANDIDATE',bindingDigest:'digest',reviewVersion:gets-1,
        changedInputs:['specDigest'],reasons:[]}})
    }
    const root=createImpactEvidenceReview({request,snapshot:{snapshotId:'new',session:'s'},baseline:'old',runId:'R'})
    const el=k=>root.querySelector('[data-'+k+']')
    await tick()
    el('actor').value='reviewer';el('reason').value='reason'
    el('confirm').checked=true
    await el('form').fire('input',{target:el('confirm')})
    const defer=root.querySelectorAll()[1]
    assert.equal(defer.disabled,false)
    await defer.fire('click')
    await defer.fire('click')
    assert.equal(posts[0].requestId,posts[1].requestId)
    assert.equal(defer.disabled,true)
    assert.match(el('status').textContent,/版が変わりました/)
    await el('reload').fire('click')
    assert.equal(gets,2)
    assert.equal(el('actor').value,'reviewer')
    assert.equal(el('confirm').checked,false)
    root.dispose()
  }finally{globalThis.document=original}
})

test('disposing during a save does not abort the write or update a detached view',async()=>{
  const original=globalThis.document
  globalThis.document={createElement:tag=>new Element(tag),createTextNode:text=>({text})}
  try{
    let finish,gets=0
    const request=async(url,options={})=>{
      if(options.method==='POST'){
        assert.equal(options.signal,undefined)
        return new Promise(resolve=>{finish=resolve})
      }
      gets++
      return response({applicability:'REUSE_CANDIDATE',bindingDigest:'d',changedInputs:[]})
    }
    const root=createImpactEvidenceReview({request,snapshot:{snapshotId:'new'},baseline:'old',runId:'R'})
    const el=k=>root.querySelector('[data-'+k+']')
    await tick()
    el('actor').value='person';el('reason').value='reason';el('confirm').checked=true
    await el('form').fire('input',{target:el('confirm')})
    const pending=root.querySelectorAll()[1].fire('click')
    root.dispose()
    finish(response({}))
    await pending
    assert.equal(gets,1)
    assert.equal(el('status').textContent,'保存中…')
  }finally{globalThis.document=original}
})
