import test from 'node:test'
import assert from 'node:assert/strict'
import {setupInteractionPreview,executionOptions,caseStatusText,executionLabels} from '../viewer/features/operation-combination/interaction-preview.mjs'

class Element {
  constructor(tag){this.tag=tag;this.children=[];this.dataset={};this.attributes={};this.textContent='';this.value=''}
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

test('execution options list unexecuted, stale and FAIL separately from gaps',()=>{
  const html=executionOptions()
  for(const key of ['not_run','stale','fail'])assert.match(html,new RegExp('value="'+key+'"'))
  assert.match(html,/未実施/);assert.match(html,/旧版/);assert.match(html,/FAIL/)
  assert.equal(caseStatusText(undefined),'')
  assert.equal(caseStatusText({execution:'stale'}),' · 実行: '+executionLabels.stale)
  assert.equal(caseStatusText({execution:'unknown_future'}),' · 実行: unknown_future')
  assert.equal(caseStatusText({execution:'not_run',plan:'unplanned'}),' · 計画: 未計画 · 実行: 未実施')
  assert.equal(caseStatusText({execution:'pass',plan:'no_requirement'}),' · 計画: 要求なし · 実行: PASS')
  assert.equal(caseStatusText({execution:'stale',plan:'planned_candidate'}),' · 計画: 計画候補（未承認） · 実行: 旧版')
  assert.equal(caseStatusText({execution:'stale',plan:'unknown_future'}),' · 計画: unknown_future · 実行: 旧版')
})

test('execution filter is sent with the pair query, combined with gaps, and statuses are shown',async()=>{
  const previous=globalThis.document
  const body=new Element('body')
  globalThis.document={body,createElement:tag=>new Element(tag),getElementById:()=>null}
  try{
    const button=new Element('button'),requests=[]
    const request=async url=>{
      const q=new URL(url,'http://localhost').searchParams
      requests.push(Object.fromEntries(q))
      const common={snapshotId:'S',previewDigest:'D'}
      const data=q.has('left')?{...common,total:1,next:null,
          cases:[{id:'C',title:'case',gaps:['missing_value'],status:{execution:'stale',plan:'planned',specification:'gap'}}]}:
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
    assert.equal(requests.at(-1).execution,undefined)
    part('execution').value='stale'
    part('execution').onchange();await flush()
    assert.equal(requests.at(-1).left,'READ')
    assert.equal(requests.at(-1).execution,'stale')
    const label=part('cases').children.flatMap(n=>n.textContent).join('|')
    assert.match(label,/不足: missing_value/)
    assert.match(label,/実行: 旧版/)
    assert.match(label,/計画: 計画済み/)
    part('gaps').onchange({target:{checked:true}});await flush()
    assert.equal(requests.at(-1).gaps,'1')
    assert.equal(requests.at(-1).execution,'stale')
    part('execution').value=''
    part('execution').onchange();await flush()
    assert.equal(requests.at(-1).execution,undefined)
  }finally{globalThis.document=previous}
})
