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
let calls=[],pending=null, paged=false, jumps=[]
const request=async(url,opts)=>{
  calls.push({url,opts})
  if(opts.method==='POST')return {ok:false,status:409}
  if(pending)return pending
  if(paged){
    const offset=+new URL(url,'http://local').searchParams.get('offset')
    return {ok:true,json:async()=>({snapshotId:'S',profileId:'P',threads:[{...thread,id:offset?'T2':'T'}],
      total:51,offset,nextOffset:offset?null:50,counts:{open:51,resolved:0,stale:0,reopened:0}})}
  }
  return {ok:true,json:async()=>({snapshotId:'S',profileId:'P',threads:[thread]})}
}
let selection={anchorRefs:['A'],targetRefs:['R']}
const view=setupReviewComments(button,{request,snapshot,getSelection:()=>selection,openAnchor:(...a)=>jumps.push(a)})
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
// The queue can reach threads beyond the first page without losing the draft.
paged=true;button.click();button.click();await flush()
find('次のページ').click();await flush()
assert.ok(find('T2 · open'))
assert.equal([...drawer.walk()].find(n=>n.tag==='textarea').value,'draft')
find('前のページ').click();await flush();assert.ok(find('T · open'))
paged=false
// The project queue remains usable when an old thread's anchor no longer exists.
selection=null;view.refresh();await flush()
const scope=[...drawer.walk()].find(n=>n.attrs['aria-label']==='レビュー指摘の範囲')
scope.value='project';scope.onchange();await flush()
const query=new URL(calls.at(-1).url,'http://local').searchParams
assert.equal(query.has('anchor'),false);assert.equal(query.has('target'),false)
assert.ok(find('T · open'));assert.ok(find('返信'))
assert.ok(find('指摘を作成するには比較画面で原文アンカーを選択してください。'))
let finish;pending=new Promise(r=>finish=r);button.click();button.click();button.click()
finish({ok:true,json:async()=>({snapshotId:'wrong',profileId:'P',threads:[]})});await flush()
assert.equal(drawer.hidden,true);assert.equal(compare.scrollTop,57)
console.log(JSON.stringify({position:true,navigation:true,conflict:true,lateDiscard:true}))
